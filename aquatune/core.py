# SPDX-License-Identifier: GPL-3.0-only
"""Shared on-disk formats. Store files by content so switching profiles is atomic."""

import hashlib
import json
import os
import re
import sys
import tempfile
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from importlib.resources import files
from pathlib import Path
from typing import NamedTuple


class Error(Exception):
    """An actionable error that can be displayed without a traceback."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def storage_id(key, source):
    return digest((key + "\n" + source).encode())


def resource(name):
    return files("aquatune").joinpath("web").joinpath(name).read_text(encoding="utf-8")


@contextmanager
def staged_file(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise Error(f"Refusing to replace symlink {path}")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".aquatune-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, mode)
        yield Path(tmp)
    finally:
        Path(tmp).unlink(missing_ok=True)


def write(path, data, mode=0o600):
    with staged_file(path, data, mode) as tmp:
        os.replace(tmp, path)


def put_or_delete(path, data, mode=0o600):
    if data is None:
        path.unlink(missing_ok=True)
    elif isinstance(data, Path):
        os.replace(data, path)
    else:
        write(path, data, mode)


class CheckedChange(NamedTuple):
    data: bytes | None
    expected: str | None
    guard: Callable[[], None] | None = None


def file_version(path):
    try:
        s = path.lstat()
    except FileNotFoundError:
        return None
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def fingerprint(path):
    if path.is_symlink():
        raise Error(f"Refusing to modify symlink {path}")
    return digest(path.read_bytes()) if path.exists() else None


def restore_if_unchanged(path, original, mode, written):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        return
    if fingerprint(path) != written:
        return
    if original is None:
        path.unlink(missing_ok=True)
        return
    with staged_file(path, original, mode) as tmp:
        if fingerprint(path) == written:
            os.replace(tmp, path)


def remove_empty(directory):
    if not directory.is_symlink() and directory.is_dir() and not any(directory.iterdir()):
        directory.rmdir()


@contextmanager
def replace_files(changes, before_commit=None):
    with ExitStack() as rollback, ExitStack() as staged:
        pending = []
        expected = {}
        guards = []
        for target, data in changes.items():
            if target.is_symlink():
                raise Error(f"Refusing to modify symlink {target}")
            previous = target.read_bytes() if target.exists() else None
            if isinstance(data, CheckedChange):
                expected[target] = data.expected
                if data.guard is not None:
                    guards.append(data.guard)
                data = data.data
            if previous != data:
                for directory in reversed(target.parents):
                    if not directory.exists():
                        directory.mkdir()
                        rollback.callback(remove_empty, directory)
                mode = target.stat().st_mode & 0o777 if target.exists() else 0o600
                written = digest(data) if data is not None else None
                if (target in expected or before_commit is not None) and data is not None:
                    data = staged.enter_context(staged_file(target, data, mode))
                pending.append((target, data, previous, mode, written))
        # Recheck even unchanged destinations before updating receipts or approvals.
        versions = {target: file_version(target) for target in expected}
        for target, original in expected.items():
            if fingerprint(target) != original:
                raise Error(f"File changed during setup: {target}. Retry after checking your files.")
        retained = versions.keys() - {row[0] for row in pending}

        def check_retained():
            for target in retained:
                if file_version(target) != versions[target]:
                    raise Error(f"File changed during setup: {target}. Retry after checking your files.")

        for guard in guards:
            guard()
        if before_commit is not None:
            before_commit()
        check_retained()
        for target, data, previous, mode, written in pending:
            if target in versions and file_version(target) != versions[target]:
                raise Error(f"File changed during setup: {target}. Retry after checking your files.")
            rollback.callback(restore_if_unchanged, target, previous, mode, written)
            put_or_delete(target, data, mode)
        check_retained()
        yield
        rollback.pop_all()


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def package_identity(item):
    return digest(
        encode([item["source"], item["revision"], item["kind"], sorted(item["files"].items())])
    )


def read_json(path, default=None):
    if not path.exists() and default is not None:
        return default
    try:
        obj = json.loads(path.read_bytes())
    except ValueError as exc:
        raise Error(f"Invalid JSON in {path}") from exc
    if not isinstance(obj, dict):
        raise Error(f"Expected a JSON object in {path}")
    return obj


def config_dir():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support"
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"])
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def identifier(value):
    key = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:80]
    return key or "item-" + digest(value.encode())[:12]


class Store:
    def __init__(self, root):
        self.root = root.expanduser().resolve()
        self.path = self.root / "profile.json"

    def read(self):
        return read_json(self.path, {"items": {}, "theme": "lagoon", "scheme": None})

    @contextmanager
    def lock(self, name):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = self.root / name
        try:
            lock.mkdir()
        except FileExistsError:
            raise Error(f"Another operation is active. If interrupted, remove empty {lock}") from None
        try:
            yield
        finally:
            lock.rmdir()

    @contextmanager
    def edit(self, changes=None, *, before_commit=None):
        with self.lock(".lock"):
            profile = self.read()
            yield profile
            with replace_files({**(changes or {}), self.path: encode(profile)}, before_commit):
                pass

    def put(self, data):
        key = digest(data)
        dest = self.root / "files" / key
        if dest.is_symlink():
            raise Error(f"Refusing to reuse symlink {dest}")
        if not dest.exists() or dest.read_bytes() != data:
            write(dest, data)
        return key

    def get(self, key):
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise Error("Invalid file ID")
        data = (self.root / "files" / key).read_bytes()
        if digest(data) != key:
            raise Error("Stored file changed. Reinstall the affected package.")
        return data

    def change(self, key, action, *, identity=None, apply_theme=None):
        changes = {}
        with self.edit(changes) as p:
            item = p["items"].get(key)
            if not item:
                raise Error(f"No installed item with ID {key}")
            if identity is not None and identity != package_identity(item):
                raise Error("Package changed. Review it again.")
            if action == "remove":
                del p["items"][key]
                if key == p["theme"]:
                    p.update(theme="lagoon", scheme=None)
                    if apply_theme:
                        changes.update(apply_theme(p))
            elif item["kind"] == "extension":
                item["enabled"] = action == "enable"
            else:
                raise Error("Use theme to select a color scheme")

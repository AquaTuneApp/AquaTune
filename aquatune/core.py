# SPDX-License-Identifier: GPL-3.0-only
"""Shared on-disk formats. Store files by content so switching profiles is atomic."""

import hashlib
import json
import os
import re
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from importlib.resources import files
from pathlib import Path


class Error(Exception):
    """An actionable error that can be displayed without a traceback."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def storage_id(key, source):
    return digest((key + "\n" + source).encode())


def resource(name):
    return files("aquatune").joinpath("web").joinpath(name).read_text(encoding="utf-8")


def write(path, data, mode=0o600):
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
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def put_or_delete(path, data, mode=0o600):
    if data is None:
        path.unlink(missing_ok=True)
    else:
        write(path, data, mode)


@contextmanager
def replace_files(changes):
    with ExitStack() as rollback:
        for target, data in changes.items():
            if target.is_symlink():
                raise Error(f"Refusing to modify symlink {target}")
            previous = target.read_bytes() if target.exists() else None
            if previous != data:
                for directory in reversed(target.parents):
                    if not directory.exists():
                        directory.mkdir()
                        rollback.callback(directory.rmdir)
                mode = target.stat().st_mode & 0o777 if target.exists() else 0o600
                rollback.callback(put_or_delete, target, previous, mode)
                put_or_delete(target, data, mode)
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
    def edit(self, changes=None):
        with self.lock(".lock"):
            profile = self.read()
            yield profile
            with replace_files({**(changes or {}), self.path: encode(profile)}):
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

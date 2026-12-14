#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# The generated offline installer includes its own ZIP payload after the shell script.
set -eu
command -v python3 >/dev/null || { echo 'Install Python 3.10 or newer first.' >&2; exit 1; }
exec python3 -I - "$0" "$@" <<'AQUATUNE_INSTALLER'
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile

if sys.version_info < (3, 10) or sys.platform != "linux" or platform.machine() != "x86_64":
    sys.exit("This package needs Linux x86-64 with Python 3.10 or newer.")
if sys.argv[2:] not in ([], ["--check"]):
    sys.exit("Usage: sh install-aquatune.sh [--check]")
source = Path(sys.argv[1]).resolve()
with source.open("rb") as stream:
    for line in stream:
        if line == b"# AQUATUNE_ARCHIVE\n":
            break
    if hashlib.sha256(stream.read()).hexdigest() != "@SHA256@":
        sys.exit("AquaTune package checksum mismatch. Get a fresh copy of the complete installer.")
print("AquaTune package verified.", flush=True)
if sys.argv[2:]:
    sys.exit(0)

prefix = Path.home() / ".local"
app = prefix / "share/aquatune/desktop"
bin_dir = prefix / "bin"
cli = bin_dir / "aquatune"
applications = prefix / "share/applications"
entry = applications / "aquatune-spotifast.desktop"
handler = applications / "aquatune.desktop"
receipt = app / ".aquatune-files.json"

def conflict(path):
    sys.exit(f"Unmanaged or modified destination: {path}. Installation stopped.")

def fingerprint(path):
    if path.is_symlink():
        return ("link", path.readlink())
    if not path.exists():
        return None
    if not path.is_file():
        conflict(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()

def restore(backup, target, written):
    if target.exists() and not target.is_file() and not target.is_symlink():
        return
    current = fingerprint(target)
    if current is not None and current != written:
        return
    if backup is None:
        target.unlink(missing_ok=True)
    elif backup.exists():
        backup.replace(target)

def remove_empty(directory):
    if not directory.is_symlink() and directory.is_dir() and not any(directory.iterdir()):
        directory.rmdir()

def desktop_path(path):
    value = str(path)
    for char in ('\\', '"', chr(96), '$'):
        value = value.replace(char, '\\' + char)
    return value.replace("%", "%%").replace("\\", "\\\\")

for directory in (prefix, prefix / "share", app.parent, app, bin_dir, applications):
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        conflict(directory)
expected = {path: fingerprint(path) for path in (cli, entry, handler, receipt)}
linked = cli.is_symlink() and cli.readlink() == app / "aquatune"
legacy_cli = (not cli.is_symlink() and cli.is_file() and
              hashlib.sha256(cli.read_bytes()).hexdigest() ==
              "bf4e44991ebda18326d217974473053cd231ab5211f6d3d0d2a53be99dc1af63")
if os.path.lexists(cli) and not (linked or legacy_cli):
    conflict(cli)
launcher = (
    "[Desktop Entry]\nType=Application\nName=Spotifast (AquaTune)\n"
    'Exec="' + desktop_path(app / "spotifast") + '"\nIcon=' + str(app / "spotifast.svg") +
    "\nTerminal=false\nCategories=AudioVideo;Audio;\n"
).encode()
if entry.is_symlink() or (entry.exists() and entry.read_bytes() != launcher):
    conflict(entry)
if receipt.is_symlink() or (receipt.exists() and not receipt.is_file()):
    conflict(receipt)
owned = json.loads(receipt.read_bytes()) if receipt.is_file() else {}
if app.is_dir() and any(app.iterdir()) and not (isinstance(owned, dict) and owned):
    conflict(app)
with ZipFile(source) as archive:
    template = archive.read("aquatune.desktop").decode()
    protocol = template.replace("Exec=aquatune open", 'Exec="' + desktop_path(cli) + '" open')
    protocol = protocol.replace("Icon=aquatune", "Icon=" + str(app / "aquatune.png")).encode()
    if handler.is_symlink() or (handler.exists() and not handler.is_file()):
        conflict(handler)
    if legacy_cli:
        safe = str(bin_dir).replace("%", "%%").replace("\\", "\\\\").replace('"', '\\"')
        previous = (
            f'Exec="{safe}/aquatune" --spotifast-bin "{safe}/spotifast" open',
            f"Exec={cli} --spotifast-bin {bin_dir / 'spotifast'} open",
        )
        if not handler.is_file() or handler.read_bytes() not in (
            template.replace("Exec=aquatune open", line).encode() for line in previous
        ):
            conflict(handler)
    elif handler.exists() and handler.read_bytes() != protocol:
        conflict(handler)
    names = archive.namelist()
    for name in names:
        target = app / name
        if target.is_symlink() or any(p.is_symlink() or (p.exists() and not p.is_dir())
                                      for p in target.parents if p.is_relative_to(app)):
            conflict(target)
        expected[target] = fingerprint(target)
        if expected[target] is not None and owned.get(name) != expected[target]:
            conflict(target)
app.parent.mkdir(parents=True, exist_ok=True)
bin_dir.mkdir(parents=True, exist_ok=True)
applications.mkdir(parents=True, exist_ok=True)

with ExitStack() as temporary:
    stage = Path(temporary.enter_context(tempfile.TemporaryDirectory(dir=app.parent)))
    with ZipFile(source) as archive:
        archive.extractall(stage)
    for name in ("aquatune", "spotifast"):
        (stage / name).chmod(0o755)
    subprocess.run([stage / "aquatune", "--version"], check=True)
    subprocess.run([stage / "spotifast", "--version"], check=True)
    subprocess.run([sys.executable, "-I", "-B", "-c",
                    "import sys; sys.path.insert(0,sys.argv[1]); import quickjs; quickjs.Context()",
                    stage / "python"], check=True)
    files = {name: hashlib.sha256((stage / name).read_bytes()).hexdigest() for name in names}
    (stage / receipt.name).write_text(json.dumps(files), encoding="utf-8")
    changes = [(stage / name, app / name) for name in names]
    if not linked:
        new = Path(temporary.enter_context(tempfile.TemporaryDirectory(dir=bin_dir))) / cli.name
        new.symlink_to(app / "aquatune")
        changes.append((new, cli))
    for path, data in ((entry, launcher), (handler, protocol)):
        if not path.exists() or path.read_bytes() != data:
            new = Path(temporary.enter_context(tempfile.TemporaryDirectory(dir=applications))) / path.name
            new.write_bytes(data)
            changes.append((new, path))
    changes.append((stage / receipt.name, receipt))
    for path, original in expected.items():
        if fingerprint(path) != original:
            conflict(path)
    with ExitStack() as rollback:
        for new, target in changes:
            for parent in reversed(target.parents):
                if parent.is_relative_to(app) and not parent.exists():
                    parent.mkdir()
                    rollback.callback(remove_empty, parent)
            written = fingerprint(new)
            if fingerprint(target) != expected[target]:
                conflict(target)
            if expected[target] is not None:
                backup = new.with_name(new.name + ".old")
                rollback.callback(restore, backup, target, written)
                target.replace(backup)
                if fingerprint(backup) != expected[target]:
                    conflict(target)
            else:
                rollback.callback(restore, None, target, written)
            if os.path.lexists(target):
                conflict(target)
            new.replace(target)
            expected[target] = written
        for path, required in expected.items():
            if fingerprint(path) != required:
                conflict(path)
        rollback.pop_all()
print("Marketplace is built into Spotifast (AquaTune).", flush=True)
if shutil.which("aquatune") != str(cli):
    print('For this shell run: export PATH="$HOME/.local/bin:$PATH"', flush=True)
for path in (cli, app / "aquatune"):
    if fingerprint(path) != expected[path]:
        conflict(path)
if subprocess.run([cli, "setup"]).returncode:
    sys.exit("AquaTune is installed. Check Spotify and retry with aquatune setup.")
subprocess.run([cli, "status"], check=True)
AQUATUNE_INSTALLER
exit 1
# AQUATUNE_ARCHIVE

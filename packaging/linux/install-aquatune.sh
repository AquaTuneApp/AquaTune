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
from pathlib import Path
from zipfile import ZipFile, is_zipfile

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
    sys.exit(f"Unmanaged or modified destination: {path}. No installation files were changed.")

def desktop_path(path):
    value = str(path)
    for char in ('\\', '"', chr(96), '$'):
        value = value.replace(char, '\\' + char)
    return value.replace("%", "%%").replace("\\", "\\\\")

def aquatune_archive(path):
    if not path.is_file() or path.is_symlink() or not is_zipfile(path):
        return False
    with ZipFile(path) as current:
        return {"__main__.py", "aquatune/__main__.py", "aquatune/clients.py", "aquatune/__init__.py"} <= set(current.namelist())

for directory in (prefix, prefix / "share", app.parent, app, bin_dir, applications):
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        conflict(directory)
linked = cli.is_symlink() and cli.readlink() == app / "aquatune"
legacy_cli = aquatune_archive(cli)
if os.path.lexists(cli) and not (linked or legacy_cli):
    conflict(cli)
launcher = (
    "[Desktop Entry]\nType=Application\nName=Spotifast (AquaTune)\n"
    'Exec="' + desktop_path(app / "spotifast") + '"\nIcon=' + str(app / "spotifast.svg") +
    "\nTerminal=false\nCategories=AudioVideo;Audio;\n"
).encode()
if entry.is_symlink() or (entry.exists() and entry.read_bytes() != launcher):
    conflict(entry)
if receipt.is_symlink():
    conflict(receipt)
owned = json.loads(receipt.read_bytes()) if receipt.is_file() else {}
legacy = (not receipt.exists() and linked and aquatune_archive(app / "aquatune")
          and (app / "spotifast").is_file() and entry.is_file())
if app.is_dir() and any(app.iterdir()) and not (owned or legacy):
    conflict(app)
with ZipFile(source) as archive:
    template = archive.read("aquatune.desktop").decode()
    protocol = template.replace("Exec=aquatune open", 'Exec="' + desktop_path(cli) + '" open')
    protocol = protocol.replace("Icon=aquatune", "Icon=" + str(app / "aquatune.png")).encode()
    old_handler = template.replace("Exec=aquatune open", 'Exec="' + desktop_path(cli) +
        '" --spotifast-bin "' + desktop_path(bin_dir / "spotifast") + '" open').encode()
    if handler.is_symlink() or (handler.exists() and handler.read_bytes() not in (
        (protocol, old_handler) if legacy_cli else (protocol,)
    )):
        conflict(handler)
    names = archive.namelist()
    for name in names:
        target = app / name
        if target.is_symlink() or any(p.is_symlink() or (p.exists() and not p.is_dir())
                                      for p in target.parents if p.is_relative_to(app)):
            conflict(target)
        if target.exists() and not (target.is_file() and (
            (legacy and name not in ("aquatune.desktop", "aquatune.png"))
            or owned.get(name) == hashlib.sha256(target.read_bytes()).hexdigest()
        )):
            conflict(target)
app.parent.mkdir(parents=True, exist_ok=True)
bin_dir.mkdir(parents=True, exist_ok=True)
applications.mkdir(parents=True, exist_ok=True)

def replace_link(dest, target):
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        new = Path(tmp) / dest.name
        new.symlink_to(target)
        new.replace(dest)

with tempfile.TemporaryDirectory(dir=app.parent) as tmp:
    stage = Path(tmp)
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
    app.mkdir(exist_ok=True)
    for name in [*names, receipt.name]:
        target = app / name
        target.parent.mkdir(parents=True, exist_ok=True)
        (stage / name).replace(target)
replace_link(cli, app / "aquatune")
alias = bin_dir / "spotifast"
if legacy and alias.is_symlink() and alias.readlink() == app / "spotifast":
    alias.unlink()
for path, data in ((entry, launcher), (handler, protocol)):
    if not path.exists() or path.read_bytes() != data:
        with tempfile.TemporaryDirectory(dir=applications) as tmp:
            new = Path(tmp) / path.name
            new.write_bytes(data)
            new.replace(path)
print("Marketplace is built into Spotifast (AquaTune).", flush=True)
if shutil.which("aquatune") != str(cli):
    print('For this shell run: export PATH="$HOME/.local/bin:$PATH"', flush=True)
if subprocess.run([cli, "setup"]).returncode:
    sys.exit("AquaTune is installed. Check Spotify and retry with aquatune setup.")
subprocess.run([cli, "status"], check=True)
AQUATUNE_INSTALLER
exit 1
# AQUATUNE_ARCHIVE

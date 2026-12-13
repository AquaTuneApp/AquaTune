#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# The generated offline installer includes its own ZIP payload after the shell script.
set -eu
command -v python3 >/dev/null || { echo 'Install Python 3.10 or newer first.' >&2; exit 1; }
exec python3 -I - "$0" "$@" <<'AQUATUNE_INSTALLER'
import hashlib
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
if cli.exists() and not (cli.is_symlink() and cli.resolve() == (app / "aquatune").resolve()):
    owned = False
    if is_zipfile(cli):
        with ZipFile(cli) as current:
            owned = "aquatune/__init__.py" in current.namelist()
    if not owned:
        sys.exit(f"An unrelated executable already exists at {cli}. It was left untouched.")
app.parent.mkdir(parents=True, exist_ok=True)
bin_dir.mkdir(parents=True, exist_ok=True)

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
    subprocess.run([sys.executable, "-I", "-c",
                    "import sys; sys.path.insert(0,sys.argv[1]); import quickjs; quickjs.Context()",
                    stage / "python"], check=True)
    app.mkdir(exist_ok=True)
    for item in stage.rglob("*"):
        if item.is_file():
            target = app / item.relative_to(stage)
            target.parent.mkdir(parents=True, exist_ok=True)
            item.replace(target)
replace_link(cli, app / "aquatune")
if not os.path.lexists(bin_dir / "spotifast"):
    replace_link(bin_dir / "spotifast", app / "spotifast")

applications = prefix / "share/applications"
applications.mkdir(parents=True, exist_ok=True)
player = str(app / "spotifast")
for char in ('\\', '"', chr(96), '$'):
    player = player.replace(char, '\\' + char)
player = player.replace("%", "%%").replace("\\", "\\\\")
entry = applications / "aquatune-spotifast.desktop"
entry.write_text(
    "[Desktop Entry]\nType=Application\nName=Spotifast (AquaTune)\n"
    'Exec="' + player + '"\nIcon=' + str(app / "spotifast.svg") +
    "\nTerminal=false\nCategories=AudioVideo;Audio;\n", encoding="utf-8"
)
print("Marketplace is built into Spotifast (AquaTune).", flush=True)
if shutil.which("aquatune") != str(cli):
    print('For this shell run: export PATH="$HOME/.local/bin:$PATH"', flush=True)
if subprocess.run([cli, "setup"]).returncode:
    print("AquaTune is installed. Check Spotify and retry with aquatune setup.", flush=True)
subprocess.run([cli, "status"], check=True)
AQUATUNE_INSTALLER
exit 1
# AQUATUNE_ARCHIVE

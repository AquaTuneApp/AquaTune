# SPDX-License-Identifier: GPL-3.0-only
"""Assemble a self-contained Windows x64 zip and offline per-user installer."""

import hashlib
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DIST = ROOT / "dist"
CACHE = ROOT / "build/windows"
VERSION = runpy.run_path(str(ROOT / "aquatune/__init__.py"))["__version__"]
PYTHON = (
    "https://www.python.org/ftp/python/3.14.10/python-3.14.10-embed-amd64.zip",
    "90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159",
)
QUICKJS = (
    "https://files.pythonhosted.org/packages/3a/a4/0ae05fdc11814a2ef93a9cb18f271bd4"
    "399f2c2bf166825bb88506d10f91/quickjs_ng-0.18.0.2-cp310-abi3-win_amd64.whl",
    "b8d7376657094402ea6c214c9017633fb015568d0242ed1cb41c19620388864d",
)


def dependency(url, sha):
    path = CACHE / url.rsplit("/", 1)[1]
    if not path.exists():
        with urlopen(url, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError(f"Invalid SHA-256 for {url}")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError(f"Remove damaged dependency {path} and try again.")
    return ZipFile(path)


def assemble(folder):
    runtime = folder / "runtime"
    with dependency(*PYTHON) as source:
        for entry in source.namelist():
            if not entry.endswith((".exe", ".cat", "._pth")):
                source.extract(entry, runtime)
    with dependency(*QUICKJS) as source:
        source.extractall(runtime / "packages")
    (runtime / "python314._pth").write_text(
        "python314.zip\n.\npackages\n..\\aquatune.pyz\n", encoding="ascii"
    )
    for name in ("spotifast.exe", "LICENSE.spotifast"):
        shutil.copyfile(DIST / name, folder / name)
    licenses = folder / "spotifast-notices"
    licenses.mkdir()
    for name in ("windows.txt", "Inter-LICENSE.txt", "NotoEmoji-LICENSE.txt", "Lucide-LICENSE.txt"):
        shutil.copyfile(DIST / licenses.name / name, licenses / name)
    shutil.copyfile(DIST / f"aquatune-{VERSION}.pyz", folder / "aquatune.pyz")
    shutil.copyfile(ROOT / "LICENSE", folder / "LICENSE")
    shutil.copyfile(ROOT / "docs/windows.md", folder / "Windows.txt")
    tool = os.environ.get("MINGW_PREFIX", "x86_64-w64-mingw32-")
    rc = folder.parent / "icon.rc"
    rc.write_text(f'1 ICON "{(HERE.parent / "aquatune.ico").as_posix()}"\n', encoding="utf-8")
    obj = folder.parent / "icon.o"
    subprocess.run([tool + "windres", rc, "-O", "coff", "-o", obj], check=True)
    subprocess.run(
        [
            tool + "gcc",
            "-Os",
            "-s",
            "-municode",
            "-static",
            HERE / "launcher.c",
            obj,
            "-o",
            folder / "aquatune.exe",
        ],
        check=True,
    )


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    if not (DIST / "spotifast.exe").is_file():
        sys.exit("Build the Spotifast Windows adapter first. See docs/windows.md.")
    subprocess.run([sys.executable, ROOT / "build.py"], check=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        work = Path(tmp)
        folder = work / "AquaTune"
        assemble(folder)
        files = sorted(p for p in folder.rglob("*") if p.is_file())
        with ZipFile(DIST / f"AquaTune-{VERSION}-windows-x64.zip", "w", ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.relative_to(work))
        # Uninstall only files in the distribution, never arbitrary user files.
        dirs = sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True)
        with (work / "uninstall.nsh").open("w", encoding="utf-8") as script:
            for cmd, paths in (("Delete", files), ("RMDir", dirs)):
                for path in paths:
                    name = str(path.relative_to(folder)).replace("/", "\\")
                    print(f'{cmd} "$INSTDIR\\{name}"', file=script)
        prefix = "/" if sys.platform == "win32" else "-"
        subprocess.run(
            [
                "makensis",
                prefix + "V2",
                prefix + "DVERSION=" + VERSION,
                prefix + "DWORK=" + str(work),
                prefix + "DDIST=" + str(DIST),
                HERE / "setup.nsi",
            ],
            check=True,
        )
    setup = DIST / f"AquaTune-Setup-{VERSION}-x64.exe"
    script = DIST / "Install-AquaTune.ps1"
    text = (HERE / script.name).read_text(encoding="utf-8")
    script.write_text(
        text.replace("@VERSION@", VERSION).replace(
            "@SHA256@", hashlib.sha256(setup.read_bytes()).hexdigest()
        ),
        encoding="ascii",
        newline="\r\n",
    )
    with ZipFile(setup.with_suffix(".zip"), "w") as bundle:
        for entry in (script, setup):
            bundle.write(entry, entry.name)


if __name__ == "__main__":
    main()

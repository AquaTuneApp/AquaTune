# SPDX-License-Identifier: GPL-3.0-only
"""Bundle the CLI, QuickJS and the native player in one offline Linux installer."""

import hashlib
import io
import runpy
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DIST = ROOT / "dist"
VERSION = runpy.run_path(str(ROOT / "aquatune/__init__.py"))["__version__"]
URL = (
    "https://files.pythonhosted.org/packages/1f/46/9e38d94a42f3f257663f1d55bb795bf0b551d9ab0fd54b53bc515aeb9492/"
    "quickjs_ng-0.18.0.2-cp310-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"
)
SHA = "46f6d9e0340a00e091b07b34000ad88fcc647e39f65302b74bbfb3603e96f378"


def main():
    wheel = ROOT / "build/linux" / URL.rsplit("/", 1)[1]
    if not wheel.exists():
        with urlopen(URL, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != SHA:
            raise ValueError("Unexpected QuickJS download")
        wheel.parent.mkdir(parents=True, exist_ok=True)
        wheel.write_bytes(data)
    if hashlib.sha256(wheel.read_bytes()).hexdigest() != SHA:
        raise ValueError(f"Damaged wheel at {wheel}")
    payload = io.BytesIO()
    with ZipFile(payload, "w", ZIP_DEFLATED) as out:
        for name in ("spotifast", "spotifast.svg", "LICENSE.spotifast"):
            out.write(DIST / name, name)
        for name in ("linux.txt", "Inter-LICENSE.txt", "NotoEmoji-LICENSE.txt", "Lucide-LICENSE.txt"):
            out.write(DIST / "spotifast-notices" / name, "spotifast-notices/" + name)
        out.write(ROOT / "LICENSE", "LICENSE")
        for name in ("aquatune.desktop", "aquatune.png"):
            out.write(ROOT / "packaging" / name, name)
        out.write(DIST / f"aquatune-{VERSION}.pyz", "aquatune")
        with ZipFile(wheel) as packages:
            for name in packages.namelist():
                if not name.endswith("/"):
                    out.writestr("python/" + name, packages.read(name))
    data = payload.getvalue()
    installer = DIST / "install-aquatune.sh"
    header = (HERE / installer.name).read_bytes()
    if not header.endswith(b"# AQUATUNE_ARCHIVE\n"):
        raise ValueError("Expected a Unix shell script with a payload marker")
    installer.write_bytes(header.replace(b"@SHA256@", hashlib.sha256(data).hexdigest().encode()) + data)
    installer.chmod(0o755)
    print(installer)


if __name__ == "__main__":
    main()

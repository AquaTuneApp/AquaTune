# SPDX-License-Identifier: GPL-3.0-only
"""Build a standalone, reproducible zipapp with its full Python/JS/CSS source."""

import hashlib
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from aquatune import __version__
from vendor import libraries

ROOT = Path(__file__).resolve().parent


def build(directory):
    directory.mkdir(exist_ok=True, parents=True)
    app = directory / f"aquatune-{__version__}.pyz"
    data = {"__main__.py": b"from aquatune.__main__ import main\nraise SystemExit(main())\n"}
    data.update(libraries(ROOT / "build" / "vendor"))
    data["aquatune/tutorial.md"] = (ROOT / "docs/plugin-tutorial.md").read_bytes()
    paths = [
        ROOT / "LICENSE",
        ROOT / "README.md",
        *ROOT.glob("docs/*.md"),
        *ROOT.glob("aquatune/*.py"),
        *ROOT.glob("aquatune/web/*"),
        *ROOT.glob("examples/*.js"),
    ]
    for path in sorted(paths):
        if path.is_file() and path.suffix in ("", ".md", ".py", ".html", ".css", ".js", ".ts"):
            data[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    with app.open("wb") as fh:
        fh.write(b"#!/usr/bin/env python3\n")
        with ZipFile(fh, "w") as archive:
            for key, content in data.items():
                info = ZipInfo(key)
                info.external_attr = 0o100644 << 16
                archive.writestr(info, content, compress_type=ZIP_DEFLATED)
    os.chmod(app, 0o755)
    sha = hashlib.sha256(app.read_bytes()).hexdigest()
    (directory / "SHA256SUMS").write_text(f"{sha}  {app.name}\n", encoding="utf-8")
    return app


if __name__ == "__main__":
    print(build(ROOT / "dist"))

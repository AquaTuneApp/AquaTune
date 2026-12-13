# SPDX-License-Identifier: GPL-3.0-only
"""Build-time dependencies for web extensions. No npm executable or install scripts."""

from hashlib import sha256
from io import BytesIO
from tarfile import open as tar_open
from urllib.request import urlopen

REACT = {
    "react": (
        "8d9bed01a672e7eaf387942d781ad47c6a43089a30a0306060f9fd5ac7870347",
        ["react.production.min.js"],
    ),
    "react-dom": (
        "031d4427a99f2f3f6cac18bbbf308594a67e4f47d10f4896fdec446505b040e0",
        ["react-dom.production.min.js", "react-dom-server-legacy.browser.production.min.js"],
    ),
}


def libraries(directory):
    result = {}
    directory.mkdir(exist_ok=True, parents=True)
    for name, (checksum, filenames) in REACT.items():
        pkg = f"{name}-18.3.1.tgz"
        path = directory / pkg
        if path.is_file():
            data = path.read_bytes()
        else:
            with urlopen(f"https://registry.npmjs.org/{name}/-/{pkg}", timeout=25) as response:
                data = response.read(4 * 1024 * 1024)
        if sha256(data).hexdigest() != checksum:
            raise ValueError(f"Integrity check failed for {pkg}")
        if not path.is_file():
            path.write_bytes(data)
        with tar_open(fileobj=BytesIO(data), mode="r:gz") as archive:
            result[f"licenses/{name}/LICENSE"] = archive.extractfile("package/LICENSE").read()
            for filename in filenames:
                result["aquatune/web/" + filename] = archive.extractfile(
                    "package/umd/" + filename
                ).read()
    return result

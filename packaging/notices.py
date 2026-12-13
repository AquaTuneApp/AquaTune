# SPDX-License-Identifier: GPL-3.0-only
"""Collect Cargo dependency attribution and exact source locations for a native build."""

import json
import subprocess
import sys
from pathlib import Path


def render(packages):
    notices = {}
    lines = [
        "Spotifast 0.18.0 with the AquaTune integration",
        "https://github.com/crmne/spotifast/tree/fbda30df6d7420b8bb07d1541c69455cc2005bdd",
        "The following inventory includes build dependencies. Source links identify the locked versions.",
        "",
    ]
    for pkg in sorted(packages, key=lambda p: (p["name"], p["version"])):
        source = pkg["source"]
        if not source:
            continue
        name, version = pkg["name"], pkg["version"]
        directory = Path(pkg["manifest_path"]).parent
        roots = [directory]
        if source.startswith("git+"):
            source = source[4:].split("?")[0].split("#")[0] + "/tree/" + source.rsplit("#", 1)[1]
            for parent in directory.parents:
                if (parent / ".git").exists():
                    roots.append(parent)
                    break
        else:
            source = f"https://crates.io/api/v1/crates/{name}/{version}/download"
        lines.extend([f"{name} {version}  {pkg['license'] or ''}", source])
        lines.extend(pkg["authors"])
        refs = []
        for root in roots:
            for path in sorted(root.iterdir()):
                if (
                    path.is_file()
                    and path.name.lower().startswith(
                        ("license", "licence", "copying", "notice", "copyright", "unlicense")
                    )
                    and path.suffix.lower() in ("", ".md", ".txt", ".rst")
                ):
                    text = path.read_text(encoding="utf-8", errors="replace").strip()
                    if text:
                        refs.append(str(notices.setdefault(text, len(notices) + 1)))
        if refs:
            lines.append("Notices " + ", ".join(dict.fromkeys(refs)))
        lines.append("")
    for text, key in notices.items():
        lines.extend((f"----- Notice {key} -----", text, ""))
    return "\n".join(lines)


if __name__ == "__main__":
    metadata = subprocess.check_output(
        ["cargo", "metadata", "--locked", "--format-version=1", *sys.argv[2:]]
    )
    Path(sys.argv[1]).write_text(render(json.loads(metadata)["packages"]), encoding="utf-8")

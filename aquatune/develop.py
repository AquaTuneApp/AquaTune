# SPDX-License-Identifier: GPL-3.0-only
"""Create, check and package extension and theme projects."""

import json
from zipfile import ZIP_DEFLATED, ZipFile

from . import market, themes
from .core import Error, encode, identifier, write

SCRIPT = """(() => {
  function start() {
    if (!window.Spicetify?.Player || !window.Spicetify?.Playbar) {
      setTimeout(start, 300);
      return;
    }
    const {Player, Playbar, showNotification} = Spicetify;
    new Playbar.Button("Track time", "clock", () => {
      const song = Player.data?.item;
      showNotification(song ? song.name + " · " + Player.formatTime(Player.getProgress()) : "Play a track first.");
    });
  }
  start();
})();
"""


def create(kind, target):
    root = target.expanduser()
    if root.exists():
        raise Error(f"Choose a new project directory. {root} already exists")
    key = identifier(root.name)
    manifest = {
        "name": root.name,
        "description": f"An AquaTune {kind}",
        "readme": "README.md",
        "preview": "preview.svg",
    }
    if kind == "extension":
        manifest["main"] = key + ".js"
        files = {manifest["main"]: SCRIPT}
    else:
        manifest.update(schemes="color.ini", usercss="user.css")
        ini = []
        for name in ("lagoon", "paper"):
            ini.append(f"[{name}]")
            ini.extend(f"{k} = {v}" for k, v in zip(themes.KEYS, themes.BUILTINS[name].split()))
            ini.append("")
        files = {
            "color.ini": "\n".join(ini),
            "user.css": '[data-testid="tracklist-row"] { border-radius: 14px; }\n',
        }
    files["README.md"] = f"# {root.name}\n\nEdit the manifest and replace the preview before sharing.\n"
    files["preview.svg"] = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 270">'
        '<rect width="480" height="270" fill="#0a1819"/>'
        '<path d="M160 135h40l20-65 40 135 20-70h40" fill="none" '
        'stroke="#66ecc0" stroke-width="12" stroke-linejoin="round"/></svg>\n'
    )
    root.mkdir(parents=True)
    for name, content in files.items():
        write(root / name, content.encode())
    write(root / "manifest.json", encode(manifest))
    print(root / "manifest.json")


def check(root, pack=False):
    root = root.expanduser().resolve()
    data = market.local(root, "manifest.json")
    entries = market.parse(data)
    contents = {"manifest.json": data}
    for entry in entries:
        pkg = market.collect(entry, root.name, None, lambda f: market.local(root, f))
        for part, blob in pkg.files.items():
            contents[market.relative(entry[part])] = blob
        for part in ("preview", "readme"):
            if entry.get(part):
                name = market.relative(entry[part])
                contents[name] = market.local(root, name)
        print(json.dumps(pkg.meta, ensure_ascii=False, indent=2))
    if pack:
        target = root.parent / (identifier(root.name) + ".zip")
        with ZipFile(target, "x", ZIP_DEFLATED) as archive:
            for name, data in sorted(contents.items()):
                archive.writestr(name, data)
        print(target)

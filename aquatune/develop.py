# SPDX-License-Identifier: GPL-3.0-only
"""Create, check and package extension and theme projects."""

import json
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from . import market, themes
from .core import Error, Store, encode, identifier, resource, write

CLASSIC = """(() => {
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


def tutorial():
    try:
        text = files("aquatune").joinpath("tutorial.md").read_text(encoding="utf-8")
    except FileNotFoundError:
        text = (Path(__file__).parents[1] / "docs/plugin-tutorial.md").read_text(encoding="utf-8")
    print(text, end="")


def create(kind, target, api=None):
    root = target.expanduser()
    if kind != "extension" and api:
        raise Error("--api is for extensions only")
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
        if api == "spicetify":
            files = {manifest["main"]: CLASSIC}
        else:
            manifest["aquatune"] = {"api": 1}
            files = {
                manifest["main"]: resource("starter.js").replace("__PLUGIN_ID__", key),
                "aquatune.d.ts": resource("aquatune.d.ts"),
            }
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
    if "aquatune" in manifest:
        files["README.md"] = (
            f"# {root.name}\n\nRewind ten seconds in Spotify and Spotifast with AquaTune API v1.\n\n"
            "Run these commands inside the project directory with AquaTune and QuickJS-NG installed.\n"
            "Read the offline guide with `aquatune tutorial`.\n\n"
            "```sh\naquatune check .\naquatune test . --press 1\naquatune pack .\n```\n\n"
            "The demo starts at 35 seconds. Expect a seek-to command with value 25.\n"
        )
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
    entries = market.parse(data, strict=True)
    contents = {"manifest.json": data}
    for entry in entries:
        if "branch" in entry:
            market.check_ref(entry["branch"])
        if not entry["name"].strip():
            raise Error("Expected a non-empty package name")
        if "main" in entry and ("schemes" in entry or "usercss" in entry):
            raise Error("Declare an extension main or theme files in separate entries")
        if "usercss" in entry and not entry["usercss"]:
            raise Error("Expected a CSS file for usercss")
        if "include" in entry:
            raise Error("Local projects do not support include. Package companion scripts separately.")
        pkg = market.collect(entry, root.name, None, lambda f: market.local(root, f))
        for part, blob in pkg.files.items():
            contents[market.relative(entry[part])] = blob
        for part in ("preview", "readme"):
            if part in entry:
                name = market.relative(entry[part])
                contents[name] = market.local(root, name)
        print(json.dumps(pkg.meta, ensure_ascii=False, indent=2))
    if pack:
        target = root.parent / (identifier(root.name) + ".zip")
        with ZipFile(target, "x", ZIP_DEFLATED) as archive:
            for name, data in sorted(contents.items()):
                archive.writestr(name, data)
        print(target)


def test_plugin(root, press=None):
    """Exercise a trusted script without touching client processes or the shared profile."""
    from .engine import Extension
    from .player import command

    pkg = market.install_source(str(root.expanduser().resolve()))
    if pkg.meta["kind"] != "extension" or pkg.meta.get("web"):
        raise Error("Expected a standalone .js extension for the native engine")
    state = {
        "title": "Demo",
        "artist": "AquaTune",
        "uri": "spotify:track:demo",
        "playing": True,
        "duration": 180000,
        "position": 35000,
        "volume": 0.5,
    }
    with TemporaryDirectory() as temp:
        try:
            script = pkg.files["main"].decode("utf-8-sig")
            plugin = Extension(Store(Path(temp)), "demo", script, state, source=pkg.meta["source"])
            first = plugin.step(state)
            if first.get("errors"):
                raise Error("Plugin test failed: " + first["errors"][0])
            if press is not None:
                if not 1 <= press <= len(first["labels"]):
                    raise Error(f"Button {press} unavailable. Actions: {first['labels']}")
                result = plugin.step(state, first["controls"][press - 1])
                if result.get("errors"):
                    raise Error("Plugin test failed: " + result["errors"][0])
                result["commands"] = first["commands"] + result["commands"]
            else:
                result = first
            for action in result["commands"]:
                command(action["action"], action.get("value"))
        except ImportError:
            raise Error("This test requires quickjs-ng==0.18.0.2") from None
        except Error:
            raise
        except Exception as exc:
            raise Error(f"Plugin test failed: {exc}") from None
    result.pop("controls", None)
    print(json.dumps(result, ensure_ascii=False, indent=2))

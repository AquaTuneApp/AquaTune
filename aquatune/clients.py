# SPDX-License-Identifier: GPL-3.0-only
"""Reversible client integration. Neither adapter reads credentials or patches binaries."""

import io
import json
import os
import re
import sys
import time
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from . import __version__, runtime, themes
from .core import (
    CheckedChange,
    Error,
    config_dir,
    digest,
    encode,
    package_identity,
    read_json,
    resource,
    write,
)


def fast_binary():
    if sys.platform == "linux" and Path(sys.argv[0]).name == "aquatune":
        sibling = Path(sys.argv[0]).resolve().with_name("spotifast")
        if sibling.is_file() and os.access(sibling, os.X_OK):
            return str(sibling)
    if sys.platform == "win32":
        binary = Path(sys.executable).with_name("spotifast.exe")
        if binary.is_file():
            return str(binary)
    return "spotifast"


def player_environment(store, args):
    env = dict(os.environ, AQUATUNE_HOME=str(store.root), AQUATUNE_SPOTIFAST_BIN=args.spotifast_bin)
    config = args.spotifast_config
    env["AQUATUNE_SPOTIFAST_CONFIG"] = str(fast_config(config).absolute()) if config else ""
    return env


def desktop(store, args):
    """Request the center page from Spotifast, including when started from the desktop."""
    import subprocess

    signal = store.root / "open-marketplace"
    env = player_environment(store, args)
    with store.lock(".open-marketplace.lock"):
        write(signal, env["AQUATUNE_SPOTIFAST_CONFIG"].encode())
        try:
            if subprocess.run(
                [args.spotifast_bin, "show"],
                env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=4,
                check=False,
            ).returncode:
                subprocess.Popen(
                    [args.spotifast_bin],
                    env=env,
                    start_new_session=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            for _ in range(80):
                if not signal.exists():
                    return
                time.sleep(0.1)
            raise Error(
                "Spotifast did not open this profile. Quit it and try again with the same settings."
            )
        except (OSError, subprocess.TimeoutExpired):
            raise Error(
                "Open Spotify and choose Marketplace, or install the AquaTune Spotifast adapter."
            ) from None
        finally:
            signal.unlink(missing_ok=True)


def process_image(pid):
    if sys.platform == "win32":
        from .windows import image

        return image(pid)
    try:
        return Path(f"/proc/{pid}/exe").resolve(strict=True)
    except OSError:
        return None


def fast_name():
    return "spotifast.exe" if sys.platform == "win32" else "spotifast"


def spotify_apps(path):
    absolute = path.absolute()
    path = Path(os.path.normpath(absolute))
    if path != absolute and (
        path != absolute.resolve() or any(parent.is_symlink() for parent in absolute.parents)
    ):
        raise Error("Spotify must be a private installation owned by your user.")
    return path if path.name == "Apps" else path / "Apps"


def spotify_root(explicit=None):
    if explicit:
        candidates = [Path(explicit).expanduser()]
    elif sys.platform == "win32":
        candidates = [config_dir() / "Spotify"]
        if os.environ.get("LOCALAPPDATA"):
            candidates.append(Path(os.environ["LOCALAPPDATA"]) / "Spotify")
    else:
        candidates = [Path.home() / ".local/share/spotify", config_dir() / "Spotify"]
    for path in candidates:
        apps = spotify_apps(path)
        if (apps / "xpui.spa").is_file() or (apps / "xpui/index.html").is_file():
            return path
    return None


def fast_config(explicit=None):
    if explicit:
        return Path(explicit).expanduser()
    if sys.platform == "win32":
        return config_dir() / "paolino" / "spotifast" / "config"
    return config_dir() / "spotifast"


def record(store, kind, path):
    key = digest(os.fsencode(path.resolve()))
    return store.root / "backups" / kind / f"{key}.json"


def running(name):
    if sys.platform == "win32":
        from .windows import running as windows_running

        return windows_running(name)
    if sys.platform != "linux" or not Path("/proc").is_dir():
        return False
    for proc in Path("/proc").glob("[0-9]*/comm"):
        try:
            if proc.stat().st_uid == os.getuid() and proc.read_text(errors="replace").strip() == name:
                return True
        except OSError:
            pass
    return False


class PlayerOpen(Error):
    pass


def check_fast_running():
    if running(fast_name()):
        raise PlayerOpen("Quit Spotifast (including its tray icon) before changing theme selection")


def check_spotify_running():
    if running("Spotify.exe" if sys.platform == "win32" else "spotify"):
        raise PlayerOpen("Quit Spotify (including its tray icon) before changing its interface")


def setup(store, explicit=None):
    """Activate the bundled Marketplace without terminating a running player."""
    path = spotify_root(explicit)
    if not path:
        return "Spotify not found. After its first launch, quit it and run aquatune setup."
    try:
        spotify(store, path, "apply")
    except PlayerOpen:
        return "Spotify is open. Quit it and run aquatune setup."
    return "Spotify is ready. Open Marketplace beside Home."


def fast_changes(store, path, profile, action="apply"):
    if path.is_symlink():
        raise Error("Spotifast needs a regular configuration directory")
    path = path.resolve()
    config = path / "settings.json"
    if not config.is_file() or config.is_symlink():
        raise Error(f"Open Spotifast once or set --spotifast-config. No settings.json in {path}")
    selected = "AquaTune.json"
    dest = path / "themes" / selected
    state = record(store, "spotifast", path)
    if dest.parent.is_symlink() or dest.is_symlink():
        raise Error("Spotifast needs a regular themes folder and palette")
    original_settings = config.read_bytes()
    settings_hash = digest(original_settings)
    settings = read_json(config)
    fields = ("custom_theme", "custom_theme_cache")
    current = dest.read_bytes() if dest.exists() else None
    old = read_json(state, {})
    if not old:
        if action == "restore":
            raise Error("No Spotifast backup for this profile")
        old = {
            "settings": {k: settings[k] for k in fields if k in settings},
            "palette": store.put(current) if current is not None else None,
        }
    if action == "backup":
        return {state: encode(old)}
    if old.get("installed", old["palette"]) != (digest(current) if current is not None else None):
        raise Error("AquaTune.json changed outside AquaTune. Preserve your edits before proceeding.")
    changes = {}
    if action == "restore":
        changes[dest] = store.get(old["palette"]) if old["palette"] else None
        if settings.get("custom_theme") == selected:
            check_fast_running()
            for key in fields:
                settings.pop(key, None)
            settings.update(old["settings"])
            changes[config] = encode(settings)
        changes[state] = None
    else:
        colors = themes.palette(store, profile)
        changes[dest] = encode(themes.spotifast(colors))
        if settings.get("custom_theme") != selected:
            check_fast_running()
            settings["custom_theme"] = selected
            settings.pop("custom_theme_cache", None)
            changes[config] = encode(settings)
        changes[state] = encode({**old, "installed": digest(changes[dest])})
    guard = check_fast_running if config in changes else None
    changes[config] = CheckedChange(changes.get(config, original_settings), settings_hash, guard)
    changes[dest] = CheckedChange(changes[dest], digest(current) if current is not None else None)
    return changes


def reset_palette(store, path, profile):
    state = read_json(record(store, "spotifast", path), {})
    if "installed" in state and read_json(path / "settings.json").get("custom_theme") == "AquaTune.json":
        return fast_changes(store, path, profile)
    return {}


def fast(store, path, action):
    changes = {}
    with store.edit(changes) as profile:
        changes.update(fast_changes(store, path, profile, action))
    return str(record(store, "spotifast", path) if action == "backup" else path / "themes/AquaTune.json")


MARKER = b"<!-- aquatune:managed -->"


def assets(store, profile):
    colors = themes.palette(store, {**profile, "theme": "lagoon", "scheme": None})
    result = {"aquatune.css": themes.spotify(colors).encode()}
    catalog = resource("index.html")
    result["aquatune-ui.css"] = resource("app.css").encode()
    result["aquatune-ui.js"] = resource("app.js").encode()
    items = {}
    for key, item in profile["items"].items():
        content = {}
        for part, sha in item["files"].items():
            blob = store.get(sha)
            content[part] = (
                list(themes.schemes(blob).items()) if part == "schemes" else blob.decode("utf-8-sig")
            )
        items[key] = {
            **item,
            "source": Path(item["source"]).name if not item["revision"] else item["source"],
            "identity": package_identity(item),
            "content": content,
        }
    data = {
        "items": items,
        "theme": profile["theme"],
        "scheme": profile["scheme"],
        "roles": themes.KEYS,
        "builtins": {k: v.split() for k, v in themes.BUILTINS.items()},
        "version": __version__,
    }
    header = (
        "(() => { if (window.Spicetify || window.AquaTune || window.AquaTuneCatalog) return;\n"
        "const style = document.createElement('link'); style.rel='stylesheet'; "
        "style.href='/aquatune.css'; document.head.append(style);\n"
        "window.AquaTuneProfile="
        + json.dumps(data)
        + ";\nwindow.AquaTunePage="
        + json.dumps(catalog)
        + ";\n"
    )
    result["aquatune.js"] = (
        header
        + runtime.browser()
        + "\n"
        + resource("catalog.js")
        + "\n"
        + resource("spotify.js")
        + "\n})();"
    ).encode()
    return result


def insert(html, files):
    if MARKER in html:
        raise Error("AquaTune markup already present. Use the original backup.")
    if re.search(
        rb"""spicetify|(?:src|href)\s*=\s*['"]?/?(?:extensions/|helper/|user\.css)""", html, re.I
    ):
        raise Error("Spotify already has another customization. Restore a clean client first.")
    tail = re.search(rb"</body\s*>", html, re.I)
    if tail is None:
        raise Error("Unrecognized Spotify HTML entry point")
    tags = [MARKER]
    for name in files:
        if name == "aquatune.js":
            tags.append(f'<script defer charset="utf-8" src="/{name}"></script>'.encode())
    return html[: tail.start()] + b"\n".join(tags) + html[tail.start() :]


def check_zip(z):
    entries = z.infolist()
    names = {i.filename for i in entries}
    if (
        "index.html" not in names
        or len(names) != len(entries)
        or sum(i.file_size for i in entries) > 512 * 1024 * 1024
    ):
        raise Error("Unexpected Spotify archive layout or size")
    if any(n.startswith("aquatune") for n in names):
        raise Error("Archive already contains AquaTune files. Recover the original backup.")
    check_customization(names)
    insert(z.read("index.html"), {})


def check_customization(names):
    if any(
        "spicetify" in name.lower() or name.lower().split("/")[0] in {"extensions", "user.css"}
        for name in names
    ):
        raise Error("Spotify already has another customization. Restore a clean client first.")


def pack(data, files):
    out = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as src, ZipFile(out, "w", ZIP_DEFLATED) as dst:
        check_zip(src)
        dst.comment = src.comment
        for info in src.infolist():
            blob = src.read(info.filename)
            dst.writestr(info, insert(blob, files) if info.filename == "index.html" else blob)
        for name, blob in files.items():
            dst.writestr(name, blob)
    return out.getvalue()


def private_spotify(target, apps):
    if target != target.resolve():
        return False
    if sys.platform == "win32":
        from .windows import private_path

        return all(private_path(p) for p in {apps.parent, apps, target.parent, target})
    private = False
    for path in (target, *target.parents):
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            return False
        if path != target and not info.st_mode & 0o011:
            private = True
        if private and apps.parent.is_relative_to(path):
            return True
    return False


def spotify(store, path, action, *, refresh=False):
    if not path:
        raise Error("Spotify Desktop not found. Pass --spotify-path /path/to/spotify")
    if action != "backup":
        check_spotify_running()
    apps = spotify_apps(path)
    folder = apps / "xpui"
    unpacked = (folder / "index.html").is_file()
    root, name = (folder, "index.html") if unpacked else (apps, "xpui.spa")
    target = root / name
    if not target.is_file() or target.is_symlink():
        raise Error(f"No regular Spotify UI found at {target}")
    if action == "apply" and not private_spotify(target, apps):
        raise Error("Spotify must be a private installation owned by your user.")
    if unpacked and action != "restore":
        check_customization(file.name for file in root.iterdir())
    state = record(store, "spotify", target)
    changes = {}
    guard = None if action == "backup" else check_spotify_running
    with store.edit(changes, before_commit=guard) as profile:
        current = target.read_bytes()
        checksum = digest(current)
        old = read_json(state, {})
        extras = {}
        for asset, expected in old.get("assets", {}).items():
            if not unpacked or not re.fullmatch(r"aquatune(?:-[a-z0-9-]+)?\.(css|js)", asset):
                raise Error("Invalid backup record")
            file = root / asset
            if file.is_symlink() or (file.exists() and digest(file.read_bytes()) != expected):
                raise Error(f"{file} changed outside AquaTune")
            if file.exists():
                extras[asset] = expected
        if old and checksum not in (old["original"], old.get("installed")):
            if not (action == "backup" and refresh):
                raise Error(
                    "Spotify was updated or edited. Check the client, then use backup spotify --refresh"
                )
            old = {}
        if not old:
            if action == "restore":
                raise Error("No Spotify backup for this client")
            if unpacked:
                insert(current, {})
            else:
                try:
                    with ZipFile(io.BytesIO(current)) as z:
                        check_zip(z)
                except BadZipFile as exc:
                    raise Error("Invalid xpui.spa archive") from exc
            old = {"original": store.put(current), "assets": extras}
        if action == "backup":
            changes[state] = encode(old)
            return str(state)
        original = store.get(old["original"])
        changes.update(dict.fromkeys(root / asset for asset in extras))
        if action == "restore":
            changes[target] = original
            changes[state] = None
        else:
            files = assets(store, profile)
            if unpacked:
                for file in files:
                    if file not in extras and (root / file).exists():
                        raise Error(f"Refusing to overwrite {root / file}")
                changes.update({root / file: data for file, data in files.items()})
                changes[target] = insert(original, files)
            else:
                changes[target] = pack(original, files)
            hashes = {k: digest(v) for k, v in files.items()} if unpacked else {}
            changes[state] = encode(
                {"original": old["original"], "installed": digest(changes[target]), "assets": hashes}
            )
        for file in changes:
            if file != state:
                expected = checksum if file == target else extras.get(file.name)
                changes[file] = CheckedChange(changes[file], expected)
        return str(target)

# SPDX-License-Identifier: GPL-3.0-only
"""Reversible client integration. Neither adapter reads credentials or patches binaries."""

import io
import json
import os
import re
import shutil
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from . import __version__, runtime, themes
from .core import Error, config_dir, digest, encode, read_json, resource, write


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


def spotify_root(explicit=None):
    if explicit:
        return Path(explicit).expanduser()
    if sys.platform == "win32":
        candidates = [config_dir() / "Spotify"]
        for parent in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(parent):
                candidates.append(Path(os.environ[parent]) / "Spotify")
        binary = shutil.which("Spotify.exe")
        if binary:
            candidates.append(Path(binary).resolve().parent)
        return next(
            (
                p
                for p in candidates
                if (p / "Apps/xpui.spa").is_file() or (p / "Apps/xpui/index.html").is_file()
            ),
            None,
        )
    candidates = [
        config_dir() / "Spotify",
        Path("/Applications/Spotify.app/Contents/Resources"),
        Path("/opt/spotify"),
        Path("/usr/share/spotify"),
        Path("/usr/lib/spotify"),
        Path.home() / ".local/share/spotify",
        Path.home()
        / ".local/share/flatpak/app/com.spotify.Client/current/active/files/extra/share/spotify",
        Path("/var/lib/flatpak/app/com.spotify.Client/current/active/files/extra/share/spotify"),
    ]
    binary = shutil.which("spotify")
    if binary:
        candidates.insert(0, Path(binary).resolve().parent)
    return next((p for p in candidates if (p / "Apps").is_dir()), None)


def fast_config(explicit=None):
    if explicit:
        return Path(explicit).expanduser()
    standard = config_dir() / "spotifast"
    if sys.platform == "win32":
        return config_dir() / "paolino" / "spotifast" / "config"
    if sys.platform == "linux" and not standard.exists():
        flatpak = Path.home() / ".var/app/rocks.spotifast.Spotifast/config/spotifast"
        if flatpak.is_dir():
            return flatpak
    return standard


def record(store, kind, path):
    key = digest(os.fsencode(path.resolve()))
    return store.root / "backups" / kind / f"{key}.json"


def put_or_delete(path, data, mode=0o600):
    if data is None:
        path.unlink(missing_ok=True)
    else:
        write(path, data, mode)


def replace_files(root, changes):
    # Restore already-written files if a later write fails.
    done = []
    try:
        for name, data in changes.items():
            target = root / name
            if target.is_symlink():
                raise Error(f"Refusing to modify symlink {target}")
            previous = target.read_bytes() if target.exists() else None
            if previous != data:
                mode = target.stat().st_mode & 0o777 if target.exists() else 0o600
                put_or_delete(target, data, mode)
                done.append((target, previous, mode))
    except Exception:
        for target, previous, mode in reversed(done):
            put_or_delete(target, previous, mode)
        raise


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


def check_fast_running(path):
    if path.resolve() == fast_config().resolve() and running(fast_name()):
        raise Error("Quit Spotifast (including its tray icon) before changing theme selection")


def setup(store, explicit=None):
    """Activate the bundled Marketplace without terminating a running player."""
    path = spotify_root(explicit)
    if not path:
        return "Spotify not found. After its first launch, quit it and run aquatune setup."
    if running("Spotify.exe" if sys.platform == "win32" else "spotify"):
        return "Spotify is open. Quit it and run aquatune setup."
    spotify(store, path, "apply")
    return "Spotify is ready. Open Marketplace beside Home."


def fast(store, path, action):
    path = path.resolve()
    if not (path / "settings.json").is_file() or (path / "settings.json").is_symlink():
        raise Error(f"Open Spotifast once or set --spotifast-config. No settings.json in {path}")
    selected = "AquaTune.json"
    rel = "themes/" + selected
    dest = path / rel
    state = record(store, "spotifast", path)
    if dest.parent.is_symlink() or dest.is_symlink():
        raise Error("Spotifast needs a regular themes folder and palette")
    with store.edit() as profile:
        settings = read_json(path / "settings.json")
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
            write(state, encode(old))
        if action == "backup":
            return str(state)
        if "installed" not in old and old["palette"] != (
            digest(current) if current is not None else None
        ):
            raise Error("Palette changed since backup. Preserve your edits before proceeding.")
        if "installed" in old and (current is None or digest(current) != old["installed"]):
            raise Error("AquaTune.json changed outside AquaTune. Preserve your edits before proceeding.")
        changes = {}
        if action == "restore":
            changes[rel] = store.get(old["palette"]) if old["palette"] else None
            if settings.get("custom_theme") == selected:
                check_fast_running(path)
                for key in fields:
                    settings.pop(key, None)
                settings.update(old["settings"])
                changes["settings.json"] = encode(settings)
        else:
            colors, _ = themes.palette(store, profile)
            changes[rel] = encode(themes.spotifast(colors))
            if settings.get("custom_theme") != selected:
                check_fast_running(path)
                settings["custom_theme"] = selected
                settings.pop("custom_theme_cache", None)
                changes["settings.json"] = encode(settings)
        replace_files(path, changes)
        if action == "restore":
            state.unlink()
        else:
            write(state, encode({**old, "installed": digest(changes[rel])}))
        return str(dest)


MARKER = b"<!-- aquatune:managed -->"


def assets(store, profile):
    colors, _ = themes.palette(store, {**profile, "theme": "lagoon", "scheme": None})
    result = {"aquatune.css": themes.spotify(colors, "").encode()}
    catalog = (
        resource("index.html")
        .replace("/app.js", "/aquatune-ui.js")
        .replace("/app.css", "/aquatune-ui.css")
    )
    result["aquatune-ui.css"] = resource("app.css").encode()
    result["aquatune-ui.js"] = resource("app.js").encode()
    items = {}
    for key, item in profile["items"].items():
        content = {part: store.get(sha).decode("utf-8-sig") for part, sha in item["files"].items()}
        items[key] = {
            **item,
            "source": Path(item["source"]).name if not item["revision"] else item["source"],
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
        "window.AquaTuneProfile="
        + json.dumps(data)
        + ";\nwindow.AquaTunePage="
        + json.dumps(catalog)
        + ";\n"
    )
    result["aquatune.js"] = (
        header + runtime.browser() + "\n" + resource("catalog.js") + "\n" + resource("spotify.js")
    ).encode()
    return result


def insert(html, files):
    if MARKER in html:
        raise Error("AquaTune markup already present. Use the original backup.")
    tail = re.search(rb"</body\s*>", html, re.I)
    if tail is None:
        raise Error("Unrecognized Spotify HTML entry point")
    tags = [MARKER, b'<link rel="stylesheet" href="/aquatune.css">']
    for name in files:
        if name == "aquatune.js":
            tags.append(f'<script defer src="/{name}"></script>'.encode())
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
    insert(z.read("index.html"), {})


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


def spotify(store, path, action, *, refresh=False):
    if not path:
        raise Error("Spotify Desktop not found. Pass --spotify-path /path/to/spotify")
    if sys.platform == "win32" and action != "backup" and running("Spotify.exe"):
        raise Error("Quit Spotify (including its tray icon) before changing its interface")
    apps = path if path.name == "Apps" else path / "Apps"
    folder = apps / "xpui"
    unpacked = (folder / "index.html").is_file()
    root, name = (folder, "index.html") if unpacked else (apps, "xpui.spa")
    target = root / name
    if not target.is_file() or target.is_symlink():
        raise Error(f"No regular Spotify UI found at {target}")
    state = record(store, "spotify", target)
    with store.edit() as profile:
        current = target.read_bytes()
        checksum = digest(current)
        old = read_json(state, {})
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
            old = {"original": store.put(current)}
            write(state, encode(old))
        if action == "backup":
            return str(state)
        original = store.get(old["original"])
        extras = old.get("assets", {})
        for asset, expected in extras.items():
            if not re.fullmatch(r"aquatune(?:-[a-z0-9-]+)?\.(css|js)", asset):
                raise Error("Invalid backup record")
            file = root / asset
            if file.exists() and digest(file.read_bytes()) != expected:
                raise Error(f"{file} changed outside AquaTune")
        changes = dict.fromkeys(extras)
        if action == "restore":
            changes[name] = original
        else:
            files = assets(store, profile)
            if unpacked:
                for file in files:
                    if file not in extras and (root / file).exists():
                        raise Error(f"Refusing to overwrite {root / file}")
                changes.update(files)
                changes[name] = insert(original, files)
            else:
                changes[name] = pack(original, files)
        replace_files(root, changes)
        if action == "restore":
            state.unlink()
        else:
            hashes = {k: digest(v) for k, v in files.items()} if unpacked else {}
            write(
                state,
                encode(
                    {"original": old["original"], "installed": digest(changes[name]), "assets": hashes}
                ),
            )
        return str(target)

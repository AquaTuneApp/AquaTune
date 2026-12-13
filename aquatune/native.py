# SPDX-License-Identifier: GPL-3.0-only
"""Request/response interface for the native Spotifast Marketplace page."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import clients, engine, market, themes, webhost
from .core import Error


def button(label, op, **args):
    return {"label": label, "op": op, **args}


def row(name, detail, *actions):
    return {"name": name, "detail": detail, "actions": actions}


def spicy(item):
    return item["source"].lower() == "spikerko/spicy-lyrics"


def hints(item):
    if spicy(item):
        return [
            "Unavailable in Spotifast. The Spicy Lyrics service only accepts the Spotify desktop interface. Spotifast lyrics are a separate feature."
        ]
    if sys.platform == "win32" and (item.get("module") or item.get("web")):
        return [*item["notes"], "This extension needs a browser. Try it in Spotify Desktop."]
    return item["notes"]


def installed(store, title="Installed", runtime=None):
    if runtime is None:
        runtime = engine.runtime_query(store)
    p = store.read()
    rows = []
    for ticket, item in p.get("downloads", {}).items():
        rows.append(
            row(
                item["name"],
                "Downloaded · " + item["source"],
                button("Install", "review", ticket=ticket),
                button("Discard", "discard", ticket=ticket),
            )
        )
    for key, item in p["items"].items():
        actions = []
        if item["kind"] == "extension":
            if item["enabled"]:
                if spicy(item):
                    actions.append(button("Spotifast lyrics", "native-lyrics", id=key))
                elif sys.platform != "win32" and (item.get("module") or item.get("web")):
                    actions.append(button("Open extension", "web", id=key))
                actions.append(button("Disable", "disable", id=key))
            else:
                actions.append(button("Trust & enable", "enable", id=key))
        else:
            actions.extend(button(scheme, "theme", id=key, scheme=scheme) for scheme in item["schemes"])
        actions.append(button("Remove", "confirm", id=key))
        output = runtime.get("items", {}).get(key, {})
        if item.get("enabled"):
            for index, label in enumerate(output.get("labels", [])):
                actions.append(button(label, "control", id=key, index=index))
        info = " · ".join([item["source"], *hints(item), output.get("note", "")]).strip(" ·")
        rows.append(row(item["name"], info, *actions))
    rows.append(
        row(
            "Built-in themes",
            "Selected: " + p["theme"],
            *(button(k.title(), "theme", id=k) for k in themes.BUILTINS),
        )
    )
    return {"title": title, "rows": rows}


def page(store, args, data):
    op = data["op"]
    if op == "search":
        query = data.get("query", "").strip().removeprefix("https://github.com/").rstrip("/")
        if re.fullmatch(market.REPO, query):
            return page(store, args, {"op": "listing", "repo": query})
        kind, number = data["kind"], data.get("page", 1)
        results = market.search(query, kind, number)
        rows = []
        current = store.read()["items"].values()
        for r in results:
            repo = r["repo"]
            if repo in {"spicetify/cli", "spicetify/marketplace"}:
                continue
            detail = r["description"]
            if repo.lower() == "spikerko/spicy-lyrics":
                detail = "Spotify only. Spicy Lyrics cannot connect from Spotifast."
            present = any(pkg["source"].lower() == repo.lower() for pkg in current)
            action = (
                button("Installed", "installed")
                if present and repo.lower() == "spikerko/spicy-lyrics"
                else button("Download", "listing", repo=repo)
            )
            rows.append({**row(repo, detail, action), "stars": r["stars"]})
        if len(results) == 20 and number < 50:
            rows.append(
                row(
                    "More results",
                    f"Page {number}",
                    button("Next", "search", kind=kind, query=query, page=number + 1),
                )
            )
        return {
            "title": "Search results" if rows else "No matching repositories",
            "rows": rows,
            "grid": True,
        }
    if op == "listing":
        repo = data["repo"]
        sha, entries = market.listing(repo)
        if len(entries) == 1 and any(
            i["source"].lower() == repo.lower() and i["name"] == entries[0]["name"]
            for i in store.read()["items"].values()
        ):
            return installed(store, "Already installed")
        if len(entries) == 1:
            return page(
                store,
                args,
                {"op": "download", "repo": repo, "name": entries[0]["name"], "revision": sha},
            )
        return {
            "title": repo,
            "rows": [
                row(
                    entry["name"],
                    entry.get("description", ""),
                    button("Download", "download", repo=repo, name=entry["name"], revision=sha),
                )
                for entry in entries
            ],
        }
    if op in ("download", "review"):
        if op == "download":
            package = market.remote(data["repo"], data["name"], manifest_sha=data["revision"])
            meta = market.stage(store, package)
            ticket = meta["ticket"]
        else:
            ticket = data["ticket"]
            meta = store.read()["downloads"][ticket]
        warning = (
            "This enables third-party JavaScript. Only install code you trust. "
            if meta["kind"] == "extension"
            else ""
        )
        detail = (
            warning
            + "Restarting stops playback. Without a system keyring you may need to sign in again."
        )
        if spicy(meta):
            detail = (
                warning
                + "Spicy Lyrics cannot connect from Spotifast. Save to your shared profile, then run aquatune apply spotify while Spotify is closed."
            )
        return {
            "title": "Download complete",
            "prompt": True,
            "rows": [
                row(
                    meta["name"],
                    detail,
                    button(
                        "Save for Spotify" if spicy(meta) else "Install & restart",
                        "install",
                        ticket=ticket,
                    ),
                    button("Continue browsing", "back"),
                ),
                row(
                    meta["source"],
                    "\n".join([*hints(meta), *("SHA-256\n" + s for s in meta["files"].values())]),
                ),
            ],
        }
    if op == "discard":
        with store.edit() as p:
            p.get("downloads", {}).pop(data["ticket"], None)
        return installed(store)
    if op == "install":
        ticket = data["ticket"]
        item = store.read()["downloads"][ticket]
        key = market.finish(store, ticket, True)
        if spicy(item):
            return installed(store, "Saved for Spotify. Spicy Lyrics is unavailable in Spotifast.")
        if item["kind"] == "theme":
            clients.fast(store, clients.fast_config(args.spotifast_config), "apply")
        return {"title": key + " installed", "restart": True}
    if op == "installed":
        return installed(store)
    key = data["id"]
    if op == "native-lyrics":
        return {"nativeLyrics": True}
    if op == "web":
        webhost.entry(store, key)
        webhost.bindings()
        pid = os.getppid()
        args_web = [
            sys.executable,
            str(Path(sys.argv[0]).resolve()),
            "--home",
            str(store.root),
            "--spotifast-bin",
            args.spotifast_bin,
            "web",
            key,
        ]
        if Path(f"/proc/{pid}/exe").resolve().name == "spotifast":
            args_web += ["--owner", str(pid)]
        subprocess.Popen(
            args_web,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return installed(store, "Opened in AquaTune")
    if op == "control":
        return installed(store, runtime=engine.runtime_query(store, key, data["index"]))
    if op == "confirm":
        return {
            "title": "Remove package?",
            "rows": [
                row(
                    key,
                    "Remove from the shared profile.",
                    button("Remove", "remove", id=key),
                    button("Cancel", "installed"),
                )
            ],
        }
    if op in ("enable", "disable", "remove"):
        store.change(key, op)
        return installed(store, "Profile updated. Reapply to share changes with Spotify.")
    if op == "theme":
        themes.select(store, key, data.get("scheme"))
        clients.fast(store, clients.fast_config(args.spotifast_config), "apply")
        return installed(store, "Theme applied to Spotifast")
    raise Error("Unknown native operation")


def respond(store, args):
    try:
        payload = json.loads(sys.stdin.buffer.read(65536))
        result = page(store, args, payload)
    except (ValueError, Error, OSError, KeyError, TypeError) as exc:
        result = {
            "title": str(exc),
            "rows": [
                row(
                    "Marketplace",
                    "Choose another repository or import a local file with aquatune install.",
                    button("Installed", "installed"),
                )
            ],
        }
    if result.get("restart"):
        # Only an action from the native client can request its own restart.
        pid = os.getppid()
        exe = clients.process_image(pid)
        if exe and exe.name.lower() == clients.fast_name():
            command = [sys.executable]
            if Path(sys.executable).name.lower() != "aquatune.exe":
                command.append(str(Path(sys.argv[0]).resolve()))
            subprocess.Popen(
                [*command, "_restart", str(pid), str(exe)],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            result = installed(store, "Installed. Restart Spotifast manually on this platform.")
    print(json.dumps(result))

# SPDX-License-Identifier: GPL-3.0-only
"""Request/response interface for the native Spotifast Marketplace page."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import clients, engine, market, themes, webhost
from .core import Error, package_identity


def button(label, op, **args):
    return {"label": label, "op": op, **args}


def row(name, detail, *actions):
    return {"name": name, "detail": detail, "actions": actions}


def hints(item):
    if sys.platform == "win32" and (item.get("module") or item.get("web")):
        return [*item["notes"], "This extension needs a browser. Try it in Spotify Desktop."]
    return item["notes"]


def installed(store, title="Installed", runtime=None):
    if runtime is None:
        runtime = engine.runtime_query(store)
    if runtime.get("timed_out"):
        title += " · Spotifast request timed out"
    elif runtime.get("player_error"):
        title += " · " + runtime["player_error"]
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
                if sys.platform == "linux" and (item.get("module") or item.get("web")):
                    actions.append(button("Open extension", "web", id=key))
                actions.append(button("Disable", "disable", id=key))
            else:
                actions.append(button("Trust & enable", "enable", id=key))
        else:
            actions.extend(button(scheme, "theme", id=key, scheme=scheme) for scheme in item["schemes"])
        actions.append(button("Remove", "confirm", id=key))
        identity = package_identity(item)
        for action in actions:
            action["identity"] = identity
        output = runtime.get("items", {}).get(key, {})
        if item.get("enabled"):
            for label, control in zip(output.get("labels", []), output.get("controls", [])):
                actions.append(button(label, "control", id=key, control=control))
        info = " · ".join([item["source"], *hints(item), output.get("note", "")]).strip(" ·")
        if item["kind"] == "extension" and not item["enabled"]:
            info += "\nSHA-256 " + item["files"]["main"]
        rows.append(row(item["name"], info, *actions))
    rows.append(
        row(
            "Built-in themes",
            "Selected: " + p["theme"],
            *(button(k.title(), "theme", id=k) for k in themes.BUILTINS),
        )
    )
    return {"title": title, "rows": rows, "kind": "installed"}


def page(store, args, data):
    def apply_theme(profile):
        return clients.fast_changes(store, clients.fast_config(args.spotifast_config), profile)

    op = data["op"]
    if op == "search":
        query = data.get("query", "").strip().removeprefix("https://github.com/").rstrip("/")
        kind, number = data["kind"], data.get("page", 1)
        if re.fullmatch(market.REPO, query):
            return page(store, args, {"op": "listing", "repo": query, "kind": kind})
        results = market.search(query, kind, number)
        rows = []
        for r in results:
            repo = r["repo"]
            if repo in {"spicetify/cli", "spicetify/marketplace"}:
                continue
            detail = r["description"]
            action = button("Download", "listing", repo=repo, kind=kind)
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
            "kind": kind,
            "query": query,
        }
    if op == "listing":
        repo = data["repo"]
        kind = data["kind"]
        sha, entries = market.listing(repo, kind=kind)
        if len(entries) == 1 and any(
            i["kind"] == kind and i["source"].lower() == repo.lower() and i["name"] == entries[0]["name"]
            for i in store.read()["items"].values()
        ):
            return installed(store, "Already installed")
        if len(entries) == 1:
            return page(
                store,
                args,
                {
                    "op": "download",
                    "kind": kind,
                    "repo": repo,
                    "name": entries[0]["name"],
                    "revision": sha,
                },
            )
        return {
            "title": repo,
            "listing": True,
            "rows": [
                row(
                    entry["name"],
                    entry.get("description", ""),
                    button(
                        "Download", "download", repo=repo, kind=kind, name=entry["name"], revision=sha
                    ),
                )
                for entry in entries
            ],
        }
    if op in ("download", "review"):
        if op == "download":
            package = market.remote(
                data["repo"], data["name"], manifest_sha=data["revision"], kind=data["kind"]
            )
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
        return {
            "title": "Download complete",
            "prompt": True,
            "rows": [
                row(
                    meta["name"],
                    detail,
                    button("Install & restart", "install", ticket=ticket),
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
        try:
            key = market.finish(store, ticket, apply_theme=apply_theme)
        except clients.PlayerOpen:
            return {"title": "Apply theme after exit", "restart": True, "deferred": ticket}
        return {"title": key + " installed", "restart": True}
    if op == "installed":
        return installed(store)
    key = data["id"]
    if op == "web":
        item, _ = webhost.entry(store, key)
        if data["identity"] != package_identity(item):
            raise Error("Package changed. Review it again.")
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
            env=clients.player_environment(store, args),
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return installed(store, "Opened in AquaTune")
    if op == "control":
        return installed(store, runtime=engine.runtime_query(store, key, data["control"]))
    if op == "confirm":
        return {
            "title": "Remove package?",
            "rows": [
                row(
                    key,
                    "Remove from the shared profile.",
                    button("Remove", "remove", id=key, identity=data["identity"]),
                    button("Cancel", "installed"),
                )
            ],
        }
    if op in ("enable", "disable", "remove"):
        store.change(
            key,
            op,
            identity=data["identity"],
            apply_theme=lambda profile: clients.reset_palette(
                store, clients.fast_config(args.spotifast_config), profile
            ),
        )
        return installed(store, "Profile updated. Reapply to share changes with Spotify.")
    if op == "theme":
        identity = None if key in themes.BUILTINS else data["identity"]
        themes.select(store, key, data.get("scheme"), identity=identity, apply_theme=apply_theme)
        return installed(store, "Theme applied to Spotifast")
    raise Error("Unknown native operation")


def respond(store, args):
    try:
        payload = json.loads(sys.stdin.buffer.read(65536))
        result = page(store, args, payload)
    except (ValueError, Error, OSError, KeyError, TypeError) as exc:
        result = {
            "title": str(exc),
            "error": True,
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
            command.extend(["_restart", str(pid), str(exe)])
            if result.get("deferred"):
                command.extend(
                    [
                        str(store.root),
                        str(clients.fast_config(args.spotifast_config)),
                        result["deferred"],
                    ]
                )
            subprocess.Popen(
                command,
                env=clients.player_environment(store, args),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif result.get("deferred"):
            result = installed(store, "Cannot restart safely. Theme saved in Downloads.")
        else:
            result = installed(store, "Installed. Restart Spotifast manually on this platform.")
    print(json.dumps(result))

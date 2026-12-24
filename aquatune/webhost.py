# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in, per-extension WebKitGTK window. The only native calls are player actions."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Full, Queue

from . import runtime, themes
from .core import Error, resource, storage_id
from .player import Player, command


def entry(store, key, expected=None):
    profile = store.read()
    item = profile["items"].get(key)
    identity = runtime.extension_identity(item)
    if not identity:
        raise Error("Enable the extension before opening it.")
    if expected is not None and identity[0] != expected:
        raise Error("Package changed. Review it again.")
    script = store.get(item["files"]["main"]).decode("utf-8-sig")
    return {**item, "content": {"main": script}}, themes.palette(store, profile)


def bindings():
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("WebKit", "6.0")
        from gi.repository import GLib, Gtk, WebKit

        return GLib, Gtk, WebKit
    except (ImportError, ValueError) as exc:
        raise Error("Web extensions require GTK 4, WebKitGTK 6 and Python GObject.") from exc


def run(store, args):
    item, palette = entry(store, args.id, getattr(args, "identity", None))
    approval = runtime.extension_identity(item)
    glib, gtk, webkit = bindings()
    gtk.init()
    player = Player(args.spotifast_bin)
    identity = storage_id(args.id, item["source"])
    base = f"https://{identity[:32]}.aquatune.invalid/"
    root = store.root / "web" / identity
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    session = webkit.NetworkSession.new(str(root / "data"), str(root / "cache"))
    manager = webkit.UserContentManager.new()
    view = webkit.WebView(network_session=session, user_content_manager=manager)
    view.get_settings().set_property("enable-developer-extras", False)
    window = gtk.Window(title="AquaTune · " + item["name"])
    window.set_icon_name("aquatune")
    window.set_default_size(960, 640)
    window.set_child(view)
    loop = glib.MainLoop()
    window.connect("close-request", lambda *_: loop.quit())
    commands = Queue(maxsize=12)
    executor = ThreadPoolExecutor(max_workers=1)
    pending = None
    ready = False
    started = False
    refresh = False

    def approved():
        if args.owner and not Path(f"/proc/{args.owner}/exe").exists():
            return False
        return runtime.extension_identity(store.read()["items"].get(args.id)) == approval

    def notify(message):
        if not approved():
            return
        code = "document.getElementById('notice').textContent=" + json.dumps(message)
        view.evaluate_javascript(code, -1, None, None, None, failed, None)

    def message(_, value):
        nonlocal refresh
        if view.get_uri() != base or not value.is_string():
            return
        raw = value.to_string()
        if len(raw) > 1024:
            return
        try:
            msg = json.loads(raw)
            action, argument = msg["action"], msg.get("value")
            if action == "refresh":
                refresh = True
                return
            command(action, argument)
            commands.put_nowait((action, argument))
        except Full:
            notify("Player command queue is full. Try again.")
        except Error as exc:
            notify(str(exc))
        except (ValueError, KeyError, TypeError):
            return

    def allow_document(_, decision, kind):
        if kind == webkit.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            return True
        if kind == webkit.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri()
            if uri.partition("#")[0] not in (base, "about:blank"):
                decision.ignore()
                return True
        return False

    def loaded(_, stage):
        nonlocal ready
        if stage == webkit.LoadEvent.FINISHED and view.get_uri() == base:
            ready = True

    def poll(for_action):
        for _ in range(4):
            try:
                action = commands.get_nowait()
            except Empty:
                break
            if not approved():
                return None
            try:
                player.control(*action)
            except Error as exc:
                glib.idle_add(notify, str(exc))
        if not approved():
            return None
        return player.read(), runtime.config(store.read()), for_action

    def failed(widget, result, _):
        try:
            widget.evaluate_javascript_finish(result)
        except glib.Error as exc:
            # Do not include request URLs or third-party exception strings in logs.
            print(f"AquaTune web host: JavaScript error {exc.code}", flush=True)
            nonlocal ready
            ready = False
            widget.load_plain_text("The extension did not start. Try reopening it from Marketplace.")

    def tick():
        nonlocal pending, started, refresh
        if not ready:
            return True
        if pending is None:
            pending = executor.submit(poll, refresh)
            refresh = False
        if not pending.done():
            return True
        result = pending.result()
        pending = None
        if result is None or not approved():
            loop.quit()
            return False
        state, config, for_action = result
        if started:
            if for_action and not state.get("error") and not commands.empty():
                state = {"error": "Player commands pending. Choose an action again."}
            code = "window.updatePlayer(..." + json.dumps([state, config, for_action]) + ");"
        elif state.get("error"):
            code = "document.getElementById('title').textContent=" + json.dumps(state["error"])
        else:
            payload = json.dumps([item, config, state, palette])
            code = (
                runtime.browser()
                + "\n"
                + resource("host.js")
                + "\nwindow.startExtension(..."
                + payload
                + ");"
            )
            started = True
        view.evaluate_javascript(code, -1, None, None, None, failed, None)
        return True

    manager.connect("script-message-received::player", message)
    manager.register_script_message_handler("player", None)
    view.connect("decide-policy", allow_document)
    view.connect("load-changed", loaded)
    view.connect("web-process-terminated", lambda *_: loop.quit())
    view.load_html(resource("host.html"), base)
    window.present()
    glib.timeout_add(200, tick)
    try:
        loop.run()
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
        window.destroy()

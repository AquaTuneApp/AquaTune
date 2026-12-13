# SPDX-License-Identifier: GPL-3.0-only
"""Loopback-only extension companion and Marketplace."""

import hmac
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, clients, engine, market, themes
from .core import Error, digest, encode, read_json, resource, write
from .player import Player


class Panel:
    def __init__(self, store, args):
        self.store, self.args = store, args
        self.player = Player(args.spotifast_bin)

    def storage(self, key):
        return self.store.root / "storage" / (digest(key.encode()) + ".json")

    def profile(self):
        p = self.store.read()
        colors, _ = themes.palette(self.store, p)
        runtime = [
            {"id": key, "code": code, "memory": read_json(self.storage(key), {})}
            for key, code in self.store.enabled(p)
            if not (p["items"][key].get("module") or p["items"][key].get("web"))
        ]
        native = engine.runtime_query(self.store)
        return {
            **p,
            "active": [] if native.get("running") else runtime,
            "native": bool(native),
            "version": __version__,
            "colors": colors,
            "builtins": {k: v.split() for k, v in themes.BUILTINS.items()},
        }

    def dispatch(self, action, body):
        store = self.store
        if action == "profile":
            return self.profile()
        if action == "state":
            return self.player.read()
        if action == "control":
            self.player.control(body["action"], body.get("value"))
        elif action == "memory":
            key, values = body["id"], body["values"]
            if (
                not isinstance(values, dict)
                or len(encode(values)) > 131072
                or not store.read()["items"].get(key, {}).get("enabled")
                or not all(isinstance(v, str) for v in values.values())
            ):
                raise Error("Invalid or oversized extension storage")
            write(self.storage(key), encode(values))
        elif action == "search":
            return market.search(body["query"], body["kind"], body["page"])
        elif action == "listing":
            revision, entries = market.listing(body["repo"])
            return {
                "revision": revision,
                "entries": [
                    {k: str(e.get(k, "")) for k in ("name", "kind", "description")} for e in entries
                ],
            }
        elif action == "inspect":
            if "code" in body:
                name = market.relative(body["name"])
                package = market.collect(
                    market.direct(name), name, None, lambda _: body["code"].encode()
                )
            else:
                package = market.remote(body["repo"], body["name"], manifest_sha=body["revision"])
            return market.stage(store, package)
        elif action == "install":
            return market.finish(store, body["ticket"], body.get("activate", False))
        elif action == "discard":
            with store.edit() as p:
                p.get("downloads", {}).pop(body["ticket"], None)
        elif action in ("enable", "disable", "remove"):
            store.change(body["id"], action)
        elif action == "theme":
            themes.select(store, body["id"], body.get("scheme"))
        elif action in ("apply", "restore"):
            if body["client"] == "spotifast":
                return clients.fast(store, clients.fast_config(self.args.spotifast_config), action)
            if body["client"] == "spotify":
                return clients.spotify(store, clients.spotify_root(self.args.spotify_path), action)
            raise Error("Unknown client")
        else:
            raise Error("No such operation")


STATIC = {
    "/": "index.html",
    "/app.js": "app.js",
    "/app.css": "app.css",
    "/frame.html": "frame.html",
    "/frame.js": "frame.js",
    "/sdk.js": "sdk.js",
    "/bridge.js": "bridge.js",
}
TYPES = {"js": "text/javascript", "html": "text/html", "css": "text/css"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-AquaTune-Instance", self.server.instance)
        child = self.path == "/frame.html"
        policy = (
            "default-src 'none'; base-uri 'none'; form-action 'none'; "
            "style-src 'self' 'unsafe-inline'; img-src data:; "
        )
        if child:
            policy += "script-src 'self' 'unsafe-inline'; frame-ancestors 'self'; sandbox allow-scripts"
        else:
            policy += "script-src 'self'; connect-src 'self'; frame-src 'self'; "
            policy += "frame-ancestors 'none'"
        self.send_header("Content-Security-Policy", policy)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self.path = self.path.partition("?")[0]
        name = STATIC.get(self.path)
        if self.headers.get("Host") != self.server.host or not name:
            return self.reply(404, b"{}")
        self.reply(200, resource(name).encode(), TYPES[name.rsplit(".", 1)[1]])

    def do_POST(self):
        if (
            self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get("Content-Type") != "application/json"
            or not hmac.compare_digest(
                self.headers.get("X-AquaTune", "").encode(), self.server.token.encode()
            )
            or not self.path.startswith("/api/")
        ):
            return self.reply(403, b'{"error":"Access denied"}')
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= market.MAX_FILE + 65536:
                raise Error("Invalid request size")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise Error("Invalid input")
            result = self.server.panel.dispatch(self.path[5:], data)
            self.reply(200, encode(result))
        except (Error, ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
            self.reply(400, encode({"error": str(exc)}))


def server(store, args):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.host = "127.0.0.1:" + str(httpd.server_port)
    httpd.token = secrets.token_urlsafe(32)
    httpd.instance = secrets.token_hex(16)
    httpd.panel = Panel(store, args)
    return httpd


def run(store, args):
    with server(store, args) as httpd:
        url = "http://" + httpd.host + "/#" + httpd.token
        print("Keep the panel open for Spotifast extensions. Stop with Ctrl+C.", flush=True)
        print(url, flush=True)
        if not args.no_open:
            webbrowser.open(url)
        httpd.serve_forever()


def desktop(store, args):
    """Request the center page from Spotifast, including when started from the desktop."""
    import subprocess

    signal = store.root / "open-marketplace"
    write(signal, b"1")
    try:
        if subprocess.run(
            [args.spotifast_bin, "show"],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=4,
            check=False,
        ).returncode:
            subprocess.Popen(
                [args.spotifast_bin],
                start_new_session=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except (OSError, subprocess.TimeoutExpired):
        signal.unlink(missing_ok=True)
        raise Error(
            "Open Spotify and choose Marketplace, or install the AquaTune Spotifast adapter."
        ) from None

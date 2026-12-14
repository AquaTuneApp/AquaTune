# SPDX-License-Identifier: GPL-3.0-only
"""Run classic extensions in individual QuickJS contexts for the native player."""

import json
import os
import secrets
import socket
import sys
import time
from pathlib import Path

from . import clients, runtime
from .core import Error, encode, read_json, resource, storage_id, write
from .player import COMMAND_TIMEOUT, URI_TIMEOUT, Player

QUERY_TIMEOUT = 2 * COMMAND_TIMEOUT + URI_TIMEOUT + 1


class Extension:
    def __init__(self, store, key, code, state, *, source, config=None):
        if sys.platform != "win32":
            root = Path.home() / ".local/share/aquatune"
            if Path(sys.argv[0]).resolve() == (root / "desktop/aquatune").resolve():
                bundled = str(root / "desktop/python")
                if bundled not in sys.path:
                    sys.path.insert(0, bundled)
            elif str(root / "python") not in sys.path:
                sys.path.append(str(root / "python"))
        import quickjs

        self.memory = store.root / "storage" / (storage_id(key, source) + ".json")
        self.ctx = quickjs.Context()
        self.ctx.set_memory_limit(32 * 1024 * 1024)
        self.ctx.set_max_stack_size(512 * 1024)
        self.ctx.set_time_limit(0.25)
        self.ctx.eval("globalThis.window=globalThis;")
        self.ctx.eval(resource("sdk.js"))
        self.ctx.eval(resource("bridge.js"))
        self.ctx.set("initialStorage", self.ctx.parse_json(json.dumps(read_json(self.memory, {}))))
        self.ctx.set("controlSession", secrets.token_hex(12))
        self.ctx.set("initialPlayer", self.ctx.parse_json(json.dumps(state)))
        self.ctx.set(
            "initialConfig", self.ctx.parse_json(json.dumps(config or runtime.config(store.read())))
        )
        self.ctx.set("hostPlatform", "Win32" if sys.platform == "win32" else "Linux x86_64")
        self.ctx.eval(resource("native.js"))
        self.ctx.eval("(function(){\n" + code + "\n})();")

    def configure(self, config):
        self.ctx.eval(f"Object.assign(Spicetify.Config,{json.dumps(config)})")

    def step(self, state, control=None):
        for _ in range(32):
            if not self.ctx.execute_pending_job():
                break
        result = json.loads(self.ctx.eval(f"step({json.dumps(state)},{json.dumps(control)})"))
        if not isinstance(result, dict):
            raise Error("Invalid extension output")
        saved = result.pop("storage", None)
        if isinstance(saved, dict) and len(encode(saved)) <= 131072:
            write(self.memory, encode(saved))
        return result


def _endpoint(root):
    if sys.platform != "win32":
        return socket.AF_UNIX, str(root / "engine.sock"), None
    info = read_json(root / "engine.json", {})
    port, secret = info.get("port"), info.get("secret")
    if (
        type(port) is not int
        or not 1 <= port <= 65535
        or not isinstance(secret, str)
        or len(secret) != 64
    ):
        raise ValueError("Invalid engine endpoint")
    return socket.AF_INET, ("127.0.0.1", port), secret


def _request(data, secret):
    request = json.loads(data)
    if not isinstance(request, dict) or type(request.get("deadline")) not in (int, float):
        raise ValueError("Invalid engine request")
    if secret is not None:
        given = request.get("secret")
        if not isinstance(given, str) or not secrets.compare_digest(given.encode(), secret.encode()):
            raise ValueError("Invalid engine key")
    return request


def runtime_query(store, key=None, control=None):
    try:
        family, address, secret = _endpoint(store.root)
        with socket.socket(family) as conn:
            conn.settimeout(QUERY_TIMEOUT + 1)
            conn.connect(address)
            deadline = time.monotonic() + QUERY_TIMEOUT
            conn.sendall(
                encode({"key": key, "control": control, "secret": secret, "deadline": deadline})
            )
            conn.shutdown(socket.SHUT_WR)
            with conn.makefile("rb") as stream:
                reply = json.load(stream)
                if not isinstance(reply, dict):
                    raise ValueError("Invalid engine response")
                return reply
    except TimeoutError as exc:
        raise Error("Spotifast engine timed out. Try again.") from exc
    except (OSError, ValueError, AttributeError, Error) as exc:
        if key is not None:
            raise Error("Spotifast engine unavailable. Try again.") from exc
        return {}


def version(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_ino, info.st_mtime_ns


def run(store, args):
    owner = os.getppid()
    root = store.root
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    windows = sys.platform == "win32"
    path = root / ("engine.json" if windows else "engine.sock")
    parent = clients.process_image(owner)

    def alive():
        if windows:
            return parent is not None and clients.process_image(owner) == parent
        return os.getppid() == owner

    client = args.spotifast_bin
    if client == "spotifast" and parent and parent.name.lower() == clients.fast_name():
        client = str(parent)
    player = Player(client)
    active = {}
    loaded, contexts, report = None, {}, {}

    def approved(key):
        return runtime.extension_identity(store.read()["items"].get(key)) == active[key]

    with socket.socket(socket.AF_INET if windows else socket.AF_UNIX) as server:
        if path.exists() and runtime_query(store).get("running"):
            return
        secret = None
        if windows:
            secret = secrets.token_hex(32)
            server.bind(("127.0.0.1", 0))
        else:
            if path.exists():
                if not path.is_socket():
                    raise Error("Invalid runtime socket path")
                path.unlink()
            server.bind(str(path))
            os.chmod(path, 0o600)
        server.listen(4)
        server.settimeout(0.6)
        if windows:
            write(path, encode({"port": server.getsockname()[1], "secret": secret}))
        try:
            while alive():
                try:
                    conn, _ = server.accept()
                except socket.timeout:
                    conn = None
                request = {}
                if conn:
                    conn.settimeout(1)
                    try:
                        if windows:
                            with conn.makefile("rb") as stream:
                                request = _request(stream.read(2049), secret)
                        else:
                            request = _request(conn.recv(2048), None)
                    except (ValueError, OSError):
                        conn.close()
                        continue
                if not alive():
                    if conn:
                        conn.close()
                    break
                deadline = time.monotonic() + QUERY_TIMEOUT
                if conn:
                    deadline = min(deadline, request["deadline"])
                current = version(store.path), version(root / "files")
                state = None
                if current != loaded:
                    profile = store.read()
                    config = runtime.config(profile)
                    approved_items = {
                        k: identity
                        for k, item in profile["items"].items()
                        if (identity := runtime.extension_identity(item))
                    }
                    contexts = {k: v for k, v in contexts.items() if approved_items.get(k) == active[k]}
                    report = {k: report[k] for k in contexts if k in report}
                    active = approved_items
                    for key in active:
                        try:
                            if key in contexts:
                                if approved(key):
                                    contexts[key].configure(config)
                                continue
                            item = profile["items"][key]
                            if item.get("web") or item.get("module"):
                                report[key] = {"web": True}
                                continue
                            script = store.get(item["files"]["main"]).decode("utf-8-sig")
                            if state is None:
                                state = player.read(deadline=deadline)
                            if state.get("error") or not approved(key):
                                continue
                            contexts[key] = Extension(
                                store, key, script, state, source=item["source"], config=config
                            )
                        except Exception as exc:
                            contexts.pop(key, None)
                            report[key] = {"note": str(exc)[:240]}
                    if state is None or not state.get("error"):
                        loaded = current
                for key, plugin in list(contexts.items()):
                    if state is None and time.monotonic() < deadline:
                        state = player.read(deadline=deadline)
                    if state is None or state.get("error") or time.monotonic() >= deadline:
                        break
                    if not approved(key):
                        report.pop(key, None)
                        continue
                    try:
                        control = request.get("control") if request.get("key") == key else None
                        result = plugin.step(state, control)
                        for cmd in result.pop("commands", []):
                            if time.monotonic() >= deadline or not approved(key):
                                break
                            state = None
                            try:
                                player.control(cmd["action"], cmd.get("value"), deadline=deadline)
                            except Error as exc:
                                result["note"] = str(exc)[:240]
                        report[key] = result
                    except Exception as exc:
                        report[key] = {"note": str(exc)[:240]}
                        del contexts[key]
                if conn:
                    with conn:
                        reply = {"running": True, "items": report}
                        if time.monotonic() >= deadline:
                            reply["timed_out"] = True
                        elif state and state.get("error"):
                            reply["player_error"] = state["error"]
                        try:
                            conn.sendall(encode(reply))
                        except OSError:
                            pass
        finally:
            if not windows or read_json(path, {}).get("secret") == secret:
                path.unlink(missing_ok=True)

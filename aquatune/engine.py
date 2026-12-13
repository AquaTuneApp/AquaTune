# SPDX-License-Identifier: GPL-3.0-only
"""Run classic extensions in individual QuickJS contexts for the native player."""

import json
import os
import socket
import sys
from pathlib import Path

from .core import Error, digest, encode, read_json, resource, write
from .player import Player


class Extension:
    def __init__(self, store, key, code, state):
        sys.path.append(str(Path.home() / ".local/share/aquatune/python"))
        import quickjs

        self.memory = store.root / "storage" / (digest(key.encode()) + ".json")
        self.ctx = quickjs.Context()
        self.ctx.set_memory_limit(32 * 1024 * 1024)
        self.ctx.set_max_stack_size(512 * 1024)
        self.ctx.set_time_limit(0.25)
        self.ctx.eval("globalThis.window=globalThis;")
        self.ctx.eval(resource("sdk.js"))
        self.ctx.eval(resource("bridge.js"))
        self.ctx.set("initialStorage", self.ctx.parse_json(json.dumps(read_json(self.memory, {}))))
        self.ctx.set("initialPlayer", self.ctx.parse_json(json.dumps(state)))
        self.ctx.eval(resource("native.js"))
        self.ctx.eval("(function(){\n" + code + "\n})();")

    def step(self, state, index=None):
        for _ in range(32):
            if not self.ctx.execute_pending_job():
                break
        result = json.loads(self.ctx.eval(f"step({json.dumps(state)},{json.dumps(index)})"))
        if not isinstance(result, dict):
            raise Error("Invalid extension output")
        saved = result.pop("storage", None)
        if isinstance(saved, dict) and len(encode(saved)) <= 131072:
            write(self.memory, encode(saved))
        return result


def runtime_query(store, key=None, index=None):
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(3)
            conn.connect(str(store.root / "engine.sock"))
            conn.sendall(encode({"key": key, "index": index}))
            with conn.makefile("rb") as stream:
                return json.load(stream)
    except (OSError, ValueError, AttributeError):
        return {}


def run(store, args):
    owner = os.getppid()
    root = store.root
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = root / "engine.sock"
    client = args.spotifast_bin
    if client == "spotifast" and Path(f"/proc/{owner}/exe").resolve().name == "spotifast":
        client = str(Path(f"/proc/{owner}/exe").resolve())
    player = Player(client)
    active_hashes = {}
    profile_time, contexts, report = None, {}, {}
    with socket.socket(socket.AF_UNIX) as server:
        if path.exists():
            if runtime_query(store).get("running"):
                return
            if not path.is_socket():
                raise Error("Invalid runtime socket path")
            path.unlink()
        server.bind(str(path))
        os.chmod(path, 0o600)
        server.listen(4)
        server.settimeout(0.6)
        try:
            while os.getppid() == owner:
                try:
                    conn, _ = server.accept()
                except socket.timeout:
                    conn = None
                request = {}
                if conn:
                    conn.settimeout(1)
                    try:
                        request = json.loads(conn.recv(2048))
                    except (ValueError, OSError):
                        conn.close()
                        continue
                if os.getppid() != owner:
                    if conn:
                        conn.close()
                    break
                current = store.path.stat().st_mtime_ns if store.path.exists() else 0
                if current != profile_time:
                    profile_time, profile = current, store.read()
                    hashes = {
                        k: item["files"]["main"]
                        for k, item in profile["items"].items()
                        if item.get("enabled")
                    }
                    contexts = {
                        k: v for k, v in contexts.items() if hashes.get(k) == active_hashes.get(k)
                    }
                    report = {k: v for k, v in report.items() if hashes.get(k) == active_hashes.get(k)}
                    active_hashes = hashes
                    for key, script in store.enabled(profile):
                        if key in contexts or key in report:
                            continue
                        try:
                            if profile["items"][key].get("web") or profile["items"][key].get("module"):
                                report[key] = {"web": True}
                                continue
                            contexts[key] = Extension(store, key, script, player.read())
                        except Exception as exc:
                            report[key] = {"note": str(exc)[:240]}
                state = player.read() if contexts else {}
                for key, plugin in list(contexts.items()):
                    try:
                        index = request.get("index") if request.get("key") == key else None
                        result = plugin.step(state, index if type(index) is int else None)
                        for cmd in result.pop("commands", []):
                            player.control(cmd["action"], cmd.get("value"))
                        report[key] = result
                    except Exception as exc:
                        report[key] = {"note": str(exc)[:240]}
                        del contexts[key]
                if conn:
                    with conn:
                        try:
                            conn.sendall(encode({"running": True, "items": report}))
                        except OSError:
                            pass
        finally:
            path.unlink(missing_ok=True)

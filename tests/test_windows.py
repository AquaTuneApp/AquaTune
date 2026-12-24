# SPDX-License-Identifier: GPL-3.0-only
"""Portable tests for the Windows desktop package."""

import importlib.util
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aquatune import clients, engine, market, native, windows
from aquatune.core import Error, Store, encode, resource, write

BAD_KEYS = ({}, {"secret": []}, {"secret": "b" * 64})


class WindowsIntegration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.roaming = self.base / "Roaming"
        self.local = self.base / "Local"
        self.store = Store(self.roaming / "aquatune")
        self._enter(patch.dict(os.environ, APPDATA=str(self.roaming), LOCALAPPDATA=str(self.local)))
        self._enter(patch.object(sys, "platform", "win32"))

    def _enter(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def test_client_discovery(self):
        missing = self.base / "Missing Spotify"
        self.assertIn("not found", clients.setup(self.store, str(missing)))
        self.assertFalse(missing.exists())
        (self.roaming / "Spotify/Apps").mkdir(parents=True)
        archive = self.local / "Spotify/Apps/xpui.spa"
        archive.parent.mkdir(parents=True)
        archive.touch()
        self.assertEqual(clients.spotify_root(), self.local / "Spotify")
        self.assertEqual(clients.fast_config(), self.roaming / "paolino/spotifast/config")
        self.assertEqual(clients.fast_config(str(self.base)), self.base)
        (self.base / "spotifast.exe").touch()
        with patch.object(sys, "executable", str(self.base / "aquatune.exe")):
            self.assertEqual(clients.fast_binary(), str(self.base / "spotifast.exe"))

    def test_close_clients_before_modifying_files(self):
        with patch.object(windows, "running", return_value=True):
            with self.assertRaisesRegex(Error, "Quit Spotifast"):
                clients.check_fast_running()
            with self.assertRaisesRegex(Error, "Quit Spotify"):
                clients.spotify(self.store, self.roaming / "Spotify", "apply")

    def test_private_roaming_install(self):
        index = self.roaming / "Spotify/Apps/xpui/index.html"
        original = b"<body>original</body>"
        write(index, original)
        self._enter(patch.object(windows, "running", return_value=False))
        private = self._enter(patch.object(windows, "private_path", return_value=False))
        with self.assertRaisesRegex(Error, "private"):
            clients.setup(self.store)
        self.assertEqual(index.read_bytes(), original)
        private.return_value = True
        self.assertIn("ready", clients.setup(self.store))
        clients.spotify(self.store, self.roaming / "Spotify", "restore")
        self.assertEqual(index.read_bytes(), original)

    def test_deploy_checks_destination_and_shortcuts_before_copy(self):
        stage = self.base / "payload"
        app = self.local / "Programs/AquaTune"
        menu = self.base / "Menu"
        write(stage / "aquatune.exe", b"new cli")
        write(stage / "runtime/library.dll", b"new library")
        for name in windows.LINKS:
            write(stage.parent / "Shortcuts" / name, b"new shortcut")
        integrate = self._enter(patch.object(windows, "integrate"))
        existing = app / "runtime/library.dll"
        write(existing, b"foreign")
        with self.assertRaises(Error):
            windows.deploy(stage, app, menu, False)
        self.assertEqual(existing.read_bytes(), b"foreign")
        self.assertFalse((app / "aquatune.exe").exists())
        existing.unlink()
        existing.parent.rmdir()
        link = menu / "Spotifast.lnk"
        write(link, b"foreign shortcut")
        with self.assertRaises(Error):
            windows.deploy(stage, app, menu, False)
        self.assertEqual(link.read_bytes(), b"foreign shortcut")
        self.assertEqual(list(app.iterdir()), [])
        link.unlink()
        windows.deploy(stage, app, menu, False)
        integrate.assert_called_once_with(app, True)
        receipt = app / windows.RECEIPT
        initial = receipt.read_bytes()
        write(stage / "aquatune.exe", b"update")
        inventory = windows.inventory

        def edit_after_inventory(*args):
            result = inventory(*args)
            existing.write_bytes(b"edited during setup")
            return result

        for operation in (
            lambda: windows.deploy(stage, app, menu, True),
            lambda: windows.remove(app, menu),
        ):
            with (
                patch.object(windows, "inventory", side_effect=edit_after_inventory),
                self.assertRaisesRegex(Error, "File changed"),
            ):
                operation()
            self.assertEqual(existing.read_bytes(), b"edited during setup")
            self.assertEqual(receipt.read_bytes(), initial)
            self.assertEqual((app / "aquatune.exe").read_bytes(), b"new cli")
            existing.write_bytes(b"new library")
        for error in (OSError, KeyboardInterrupt):
            integrate.side_effect = error
            with self.assertRaises(error):
                windows.deploy(stage, app, menu, True)
            self.assertEqual((app / "aquatune.exe").read_bytes(), b"new cli")
            with self.assertRaises(error):
                windows.remove(app, menu)
            self.assertEqual(receipt.read_bytes(), initial)
            self.assertEqual(existing.read_bytes(), b"new library")
            self.assertEqual(link.read_bytes(), b"new shortcut")
        integrate.side_effect = None
        windows.deploy(stage, app, menu, True)
        self.assertEqual((app / "aquatune.exe").read_bytes(), b"update")
        write(existing, b"manual change")
        with self.assertRaises(Error):
            windows.deploy(stage, app, menu, True)
        self.assertEqual(existing.read_bytes(), b"manual change")

    def test_path_is_idempotent_and_preserves_other_entries(self):
        directory = r"C:\Users\Demo User\AppData\Local\Programs\AquaTune"
        before = r"%USERPROFILE%\bin;C:\AquaTuneTools"
        updated = windows.user_path(before, directory, True)
        self.assertEqual(updated, before + ";" + directory)
        self.assertEqual(windows.user_path(updated, directory.upper(), True), updated)
        self.assertEqual(windows.user_path(updated, directory, False), before)
        quoted = '"' + directory + '\\"'
        self.assertEqual(windows.user_path(quoted, directory, True), quoted)
        self.assertEqual(windows.user_path("", directory, True), directory)

    def test_invalid_endpoint_and_secret(self):
        endpoint = self.store.root / "engine.json"
        for port in ("123", 0, -1, 65536, True):
            write(endpoint, encode({"port": port, "secret": "a" * 64}))
            self.assertEqual(engine.runtime_query(self.store), {})
        for data in (b"[]", b"{}"):
            with self.assertRaises(ValueError):
                engine._request(data, "a" * 64)
        request = {"deadline": time.monotonic() + 10, "key": "ok", "control": "press"}
        for fields in BAD_KEYS:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                engine._request(encode({**request, **fields}), "a" * 64)
        valid = {**request, "secret": "a" * 64}
        self.assertEqual(engine._request(encode(valid), "a" * 64), valid)

    @contextmanager
    def running_engine(self, *, mock_read=True):
        ready = threading.Event()
        alive = threading.Event()
        alive.set()

        def publish(path, data):
            write(path, data)
            ready.set()

        self._enter(
            patch.object(
                clients,
                "process_image",
                side_effect=lambda _: self.base / "spotifast.exe" if alive.is_set() else None,
            )
        )
        self._enter(patch.object(engine, "write", side_effect=publish))
        if mock_read:
            self._enter(patch.object(engine.Player, "read", return_value={}))
        args = SimpleNamespace(spotifast_bin="spotifast")
        thread = threading.Thread(target=engine.run, args=(self.store, args), daemon=True)
        thread.start()
        try:
            self.assertTrue(ready.wait(3))
            yield args
        finally:
            alive.clear()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertFalse((self.store.root / "engine.json").exists())

    @unittest.skipUnless(importlib.util.find_spec("quickjs"), "quickjs-ng not installed")
    def test_failed_reads_preserve_loop_until_player_stops(self):
        example = Path(__file__).parents[1] / "examples/loop.js"
        market.install_source(str(example)).save(self.store, enable=True)
        playing = "playing\tSong\tArtist\tAlbum\t35000\t180000\t50\toff\toff"
        response = None
        commands = []

        def run(argv, **kwargs):
            if argv[1] == "now-playing":
                if response is None:
                    raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
                return SimpleNamespace(returncode=0, stdout=response)
            commands.append(argv[1:])
            return SimpleNamespace(returncode=0, stdout="")

        def button(page):
            return next(a for a in page["rows"][0]["actions"] if a["op"] == "control")

        with (
            patch("subprocess.run", side_effect=run),
            patch("shutil.which", return_value=None),
            self.running_engine(mock_read=False) as args,
        ):
            self.assertIn("command timed out", native.installed(self.store)["title"])
            response = playing
            first = button(native.installed(self.store))
            second = button(native.page(self.store, args, first))
            response = playing.replace("35000", "42000")
            stop = button(native.page(self.store, args, second))
            self.assertIn("Stop loop", stop["label"])
            response = None
            failed = native.page(self.store, args, stop)
            self.assertIn("command timed out", failed["title"])
            self.assertEqual(button(failed), stop)
            response = playing
            self.assertEqual(button(native.installed(self.store)), stop)
            self.assertEqual(commands, [["seek-to", "35"]])
            response = "stopped"
            self.assertEqual(button(native.installed(self.store))["label"], "Loop · set A")

    @unittest.skipUnless(importlib.util.find_spec("quickjs"), "quickjs-ng not installed")
    def test_startup_reads_playback_after_another_plugin_changes_tracks(self):
        skip = b'AquaTune.register({id:"skip", setup({player}) { player.next(); }});'
        rewind = b"""AquaTune.register({id:"rewind", setup({player}) {
            player.seek(player.snapshot().positionMs - 10000);
        }});"""
        for name, code in (("skip.js", skip), ("rewind.js", rewind)):
            market.collect(market.direct(name), name, None, lambda _: code).save(self.store, enable=True)
        state = {"title": "First", "position": 35000, "duration": 180000}
        commands = []

        def control(action, value, **kwargs):
            commands.append((action, value))
            if action == "next":
                state.update(title="Second", position=0)

        with (
            patch.object(engine.Player, "read", side_effect=lambda **_: state.copy()),
            patch.object(engine.Player, "control", side_effect=control),
            self.running_engine(mock_read=False),
        ):
            engine.runtime_query(self.store)
            self.assertEqual(commands, [("next", None), ("seek-to", 0)])

    @unittest.skipUnless(importlib.util.find_spec("quickjs"), "quickjs-ng not installed")
    def test_control_reads_playback_after_another_plugin_changes_tracks(self):
        skip = b"""Spicetify.Player.addEventListener("onprogress", () => {
            if (Spicetify.Player.getProgress() === 36000) Spicetify.Player.next();
        });"""
        rewind = resource("starter.js").replace("__PLUGIN_ID__", "rewind-ten").encode()
        for name, code in (("skip.js", skip), ("rewind.js", rewind)):
            market.collect(market.direct(name), name, None, lambda _: code).save(self.store, enable=True)
        state = {"title": "First", "uri": "spotify:track:first", "position": 35000, "duration": 180000}
        commands = []

        def control(action, value, **kwargs):
            commands.append((action, value))
            if action == "next":
                state.update(title="Second", uri="spotify:track:second", position=0)

        with (
            patch.object(engine.Player, "read", side_effect=lambda **_: state.copy()),
            patch.object(engine.Player, "control", side_effect=control),
            self.running_engine(mock_read=False) as args,
        ):
            row = native.installed(self.store)["rows"][1]
            action = next(a for a in row["actions"] if a["label"] == "−10 s")
            state["position"] = 36000
            native.page(self.store, args, action)
            self.assertEqual(commands, [("next", None), ("seek-to", 0)])

    @unittest.skipUnless(importlib.util.find_spec("quickjs"), "quickjs-ng not installed")
    def test_engine_rechecks_approval_after_reads_and_between_commands(self):
        script = b"""new Spicetify.Playbar.Button("Skip", "play", () => {
            Spicetify.LocalStorage.set("pressed", "yes");
            Spicetify.Player.next();
            Spicetify.Player.pause();
        });"""
        entry = market.direct("skip.js")
        package = market.collect(entry, "octo/player", "a" * 40, lambda _: script)
        replacement = market.collect(entry, "octo/player", "b" * 40, lambda _: script)
        key = package.save(self.store, enable=True)

        def disable(**kwargs):
            self.store.change(key, "disable")
            return {}

        def replace(*args, **kwargs):
            replacement.save(self.store, replace=True, enable=True)

        with (
            patch.object(engine, "Extension", wraps=engine.Extension) as load,
            patch.object(engine.Player, "read", side_effect=disable, return_value={}) as read,
            patch.object(engine.Player, "control", side_effect=replace) as control,
            self.running_engine(mock_read=False),
        ):
            self.assertEqual(engine.runtime_query(self.store)["items"], {})
            load.assert_not_called()
            read.side_effect = None
            self.store.change(key, "enable")
            action = engine.runtime_query(self.store)["items"][key]["controls"][0]
            read.side_effect = disable
            engine.runtime_query(self.store, key, action)
            control.assert_not_called()
            self.assertFalse((self.store.root / "storage").exists())
            read.side_effect = None
            self.store.change(key, "enable")
            action = engine.runtime_query(self.store)["items"][key]["controls"][0]
            engine.runtime_query(self.store, key, action)
            self.assertEqual([call.args for call in control.call_args_list], [("next", None)])
            new_action = engine.runtime_query(self.store)["items"][key]["controls"][0]
            self.assertNotEqual(new_action, action)

    @unittest.skipUnless(importlib.util.find_spec("quickjs"), "quickjs-ng not installed")
    def test_progress_command_invalidates_pending_rewind_in_same_extension(self):
        skip = """Spicetify.Player.addEventListener("onprogress", () => {
            if (Spicetify.Player.getProgress() === 36000) Spicetify.Player.next();
        });"""
        script = skip + resource("starter.js").replace("__PLUGIN_ID__", "rewind-ten")
        plugin = engine.Extension(self.store, "both", script, {}, source="fixture")
        state = {"title": "First", "position": 35000, "duration": 180000}
        action = plugin.step(state)["controls"][0]
        result = plugin.step({**state, "position": 36000}, action)
        self.assertEqual(result["commands"], [{"action": "next"}])
        self.assertIn("Choose an action again", result["note"])
        second = plugin.step({**state, "title": "Second", "position": 0})
        result = plugin.step({**state, "title": "Second", "position": 0}, second["controls"][0])
        self.assertEqual(result["commands"], [{"action": "seek-to", "value": 0}])

    @unittest.skipUnless(importlib.util.find_spec("quickjs"), "quickjs-ng not installed")
    def test_engine_keeps_healthy_controls_after_load_and_command_errors(self):
        repaired = b'new Spicetify.Playbar.Button("Recovered","play",()=>Spicetify.Player.play());'
        broken = market.collect(market.direct("bad.js"), "octo/bad", None, lambda _: repaired)
        broken.save(self.store, enable=True)
        (self.store.root / "files" / broken.meta["files"]["main"]).write_bytes(b"damaged")
        script = b'new Spicetify.Playbar.Button("Next","play",()=>Spicetify.Player.next());'
        market.collect(market.direct("ok.js"), "octo/ok", None, lambda _: script).save(
            self.store, enable=True
        )
        with (
            patch.object(
                engine.Player, "control", side_effect=[Error("temporarily offline"), None]
            ) as control,
            self.running_engine() as args,
        ):
            rows = native.installed(self.store)["rows"]
            self.assertIn("Reinstall", rows[0]["detail"])
            action = next(a for a in rows[1]["actions"] if a["label"] == "Next")
            before = self.store.read()
            broken.save(self.store, enable=True, replace=True)
            self.assertEqual(self.store.read(), before)
            rows = native.installed(self.store)["rows"]
            self.assertIn("Recovered", [a["label"] for a in rows[0]["actions"]])
            self.assertIn(action, rows[1]["actions"])
            first = native.page(self.store, args, action)["rows"][1]
            self.assertIn("temporarily offline", first["detail"])
            again = next(a for a in first["actions"] if a["label"] == "Next")
            second = native.page(self.store, args, again)["rows"][1]
            self.assertNotIn("offline", second["detail"])
            self.assertEqual(control.call_count, 2)
            self.assertEqual(control.call_args.args, ("next", None))
            self.assertGreater(control.call_args.kwargs["deadline"], time.monotonic())
            self.assertLessEqual(
                control.call_args.kwargs["deadline"], time.monotonic() + engine.QUERY_TIMEOUT
            )

    @unittest.skipUnless(importlib.util.find_spec("quickjs"), "quickjs-ng not installed")
    def test_engine_timeout_preserves_retained_controls_on_theme_change(self):
        for label in ("First", "Last"):
            script = f"""new Spicetify.Playbar.Button("{label}", "play", () => {{
                if (Spicetify.Config.current_theme !== "paper") return;
                Spicetify.Player.next();
                Spicetify.Player.pause();
            }});""".encode()
            market.collect(market.direct(label + ".js"), label, None, lambda _: script).save(
                self.store, enable=True
            )

        now = time.monotonic()

        def exhaust(action, value, *, deadline):
            nonlocal now
            now = deadline

        with (
            patch.object(engine, "time", SimpleNamespace(monotonic=lambda: now)),
            patch.object(engine.Player, "control", side_effect=exhaust) as control,
            self.running_engine() as args,
        ):
            rows = native.installed(self.store)["rows"]
            first, last = [next(a for a in row["actions"] if a["op"] == "control") for row in rows[:2]]
            with self.store.edit() as profile:
                profile["theme"] = "paper"
            page = native.page(self.store, args, first)
            self.assertIn("timed out", page["title"])
            self.assertIn(last, page["rows"][1]["actions"])
            self.assertEqual(control.call_count, 1)
            self.assertEqual(control.call_args.args, ("next", None))
            control.side_effect = None
            self.assertNotIn("timed out", native.page(self.store, args, last)["title"])
            self.assertEqual(control.call_count, 3)

    def test_loopback_query_and_parent_exit(self):
        market.collect(market.direct("ok.js"), "octo/ok", None, lambda _: b"void 0").save(
            self.store, enable=True
        )

        def step(state, control):
            return {"commands": [{"action": "next"}] if control == "press" else []}

        with (
            patch.object(engine, "Extension") as extension,
            patch("subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="")) as player,
            self.running_engine(),
        ):
            extension.return_value.step.side_effect = step
            family, address, _ = engine._endpoint(self.store.root)
            self.assertEqual((family, address[0]), (socket.AF_INET, "127.0.0.1"))
            for fields in BAD_KEYS:
                with self.subTest(fields=fields), socket.create_connection(address, timeout=2) as conn:
                    request = {"deadline": time.monotonic() + 10, "key": "ok", "control": "press"}
                    conn.sendall(encode({**request, **fields}))
                    conn.shutdown(socket.SHUT_WR)
                    self.assertEqual(conn.recv(128), b"")
                player.assert_not_called()
            result = engine.runtime_query(self.store, "ok", "press")
            self.assertEqual(result, {"running": True, "items": {"ok": {}}})
            self.assertEqual(player.call_count, 1)
            self.assertEqual(player.call_args.args, ([str(self.base / "spotifast.exe"), "next"],))

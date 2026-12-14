# SPDX-License-Identifier: GPL-3.0-only
"""Portable tests for the Windows desktop package."""

import importlib.util
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aquatune import clients, engine, market, native, windows
from aquatune.core import Error, Store, encode, write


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
        for data in (b"[]", b"{}", b'{"secret":[]}', b'{"secret":"incorrect"}'):
            with self.assertRaises(ValueError):
                engine._request(data, "a" * 64)

    @unittest.skipUnless(importlib.util.find_spec("quickjs"), "quickjs-ng not installed")
    def test_engine_keeps_healthy_controls_after_load_and_command_errors(self):
        broken = market.collect(market.direct("bad.js"), "octo/bad", None, lambda _: b"void 0")
        broken.save(self.store, enable=True)
        (self.store.root / "files" / broken.meta["files"]["main"]).write_bytes(b"damaged")
        script = b'new Spicetify.Playbar.Button("Next","play",()=>Spicetify.Player.next());'
        market.collect(market.direct("ok.js"), "octo/ok", None, lambda _: script).save(
            self.store, enable=True
        )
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
        self._enter(patch.object(engine.Player, "read", return_value={}))
        control = self._enter(
            patch.object(engine.Player, "control", side_effect=[Error("temporarily offline"), None])
        )
        args = SimpleNamespace(spotifast_bin="spotifast")
        thread = threading.Thread(target=engine.run, args=(self.store, args), daemon=True)
        thread.start()
        try:
            self.assertTrue(ready.wait(3))
            rows = native.installed(self.store)["rows"]
            self.assertIn("Reinstall", rows[0]["detail"])
            action = next(a for a in rows[1]["actions"] if a["label"] == "Next")
            first = native.page(self.store, args, action)["rows"][1]
            self.assertIn("temporarily offline", first["detail"])
            again = next(a for a in first["actions"] if a["label"] == "Next")
            second = native.page(self.store, args, again)["rows"][1]
            self.assertNotIn("offline", second["detail"])
            self.assertEqual(control.call_count, 2)
            self.assertEqual(control.call_args.args, ("next", None))
            self.assertLessEqual(
                control.call_args.kwargs["deadline"], time.monotonic() + engine.QUERY_TIMEOUT
            )
        finally:
            alive.clear()
            thread.join(2)

    def test_loopback_query_and_parent_exit(self):
        parent = self.base / "spotifast.exe"
        ready = threading.Event()
        running = threading.Event()
        running.set()

        def image(_):
            return parent if running.is_set() else None

        def publish(path, data):
            write(path, data)
            ready.set()

        args = SimpleNamespace(spotifast_bin="spotifast")
        with (
            patch.object(clients, "process_image", side_effect=image),
            patch.object(engine, "write", side_effect=publish),
        ):
            thread = threading.Thread(target=engine.run, args=(self.store, args), daemon=True)
            thread.start()
            try:
                self.assertTrue(ready.wait(3))
                family, address, _ = engine._endpoint(self.store.root)
                self.assertEqual((family, address[0]), (socket.AF_INET, "127.0.0.1"))
                with socket.create_connection(address, timeout=2) as conn:
                    conn.sendall(b'{"secret":"wrong"}')
                    conn.shutdown(socket.SHUT_WR)
                    self.assertEqual(conn.recv(128), b"")
                self.assertEqual(engine.runtime_query(self.store), {"running": True, "items": {}})
            finally:
                running.clear()
                thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertFalse((self.store.root / "engine.json").exists())

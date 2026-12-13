# SPDX-License-Identifier: GPL-3.0-only
"""Portable tests for the Windows desktop package."""

import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aquatune import clients, engine, windows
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
        self._enter(patch.object(clients.shutil, "which", return_value=None))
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
                clients.check_fast_running(clients.fast_config())
            with self.assertRaisesRegex(Error, "Quit Spotify"):
                clients.spotify(self.store, self.roaming / "Spotify", "apply")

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

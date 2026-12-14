# SPDX-License-Identifier: GPL-3.0-only
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aquatune import clients, engine, market, native, themes, webhost
from aquatune.core import Error, Store


class Compatibility(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.store = Store(self.root)

    def test_start_page_in_player(self):
        config = self.root / "test config"
        args = SimpleNamespace(spotifast_bin="spotifast", spotifast_config=config)
        signal = self.root / "open-marketplace"

        def consume(command, *, env, **kwargs):
            self.assertEqual(command, ["spotifast", "show"])
            self.assertEqual(env["AQUATUNE_HOME"], str(self.store.root))
            self.assertEqual(env["AQUATUNE_SPOTIFAST_CONFIG"], str(config))
            self.assertEqual(signal.read_bytes(), str(config).encode())
            signal.unlink()
            return SimpleNamespace(returncode=0)

        with (
            patch("subprocess.run", side_effect=consume),
            patch("webbrowser.open") as browser,
        ):
            clients.desktop(self.store, args)
            browser.assert_not_called()
        with (
            patch("subprocess.run", return_value=SimpleNamespace(returncode=0)),
            patch("aquatune.clients.time.sleep"),
            self.assertRaisesRegex(Error, "did not open this profile"),
        ):
            clients.desktop(self.store, args)
        self.assertFalse(signal.exists())

    def test_open_owns_signal_until_timeout_or_acknowledgment(self):
        args = SimpleNamespace(spotifast_bin="spotifast", spotifast_config=self.root / "first")
        other = SimpleNamespace(spotifast_bin="spotifast", spotifast_config=None)
        signal = self.root / "open-marketplace"

        def overlap(*command, **kwargs):
            for retry in (args, other):
                with patch("subprocess.run") as launch, self.assertRaisesRegex(Error, "active"):
                    clients.desktop(self.store, retry)
                launch.assert_not_called()
                self.assertEqual(signal.read_text(), str(args.spotifast_config))
            return SimpleNamespace(returncode=0)

        with (
            patch("subprocess.run", side_effect=overlap),
            patch("aquatune.clients.time.sleep"),
            self.assertRaisesRegex(Error, "did not open this profile"),
        ):
            clients.desktop(self.store, args)
        self.assertFalse(signal.exists())

        def start(*command, **kwargs):
            self.assertEqual(signal.read_bytes(), b"")
            signal.unlink()
            with self.assertRaisesRegex(Error, "active"):
                clients.desktop(self.store, args)

        with (
            patch("subprocess.run", return_value=SimpleNamespace(returncode=1)),
            patch("subprocess.Popen", side_effect=start),
        ):
            clients.desktop(self.store, other)
        self.assertFalse(signal.exists())

    def test_review_same_bytes_two_sources(self):
        tickets = []
        for name in ["first.js", "second.js"]:
            pkg = market.collect(market.direct(name), name, None, lambda _: b"void 0")
            tickets.append(market.stage(self.store, pkg)["ticket"])
        self.assertNotEqual(*tickets)
        self.assertEqual(market.finish(self.store, tickets[0]), "first")
        self.assertEqual(list(self.store.read()["downloads"]), [tickets[1]])

    def test_web_modules_trust(self):
        pkg = market.collect(market.direct("clock.mjs"), "demo/clock", None, lambda _: b"export {}")
        key = pkg.save(self.store)
        with self.assertRaises(Error):
            webhost.entry(self.store, key)
        self.store.change(key, "enable")
        item, colors = webhost.entry(self.store, key)
        self.assertTrue(item["web"])
        self.assertEqual(item["content"]["main"], "export {}")
        self.assertIn("main", colors)
        for platform in ("linux", "win32"):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform):
                rows = native.installed(self.store, runtime={})["rows"]
                self.assertEqual("web" in [a["op"] for a in rows[0]["actions"]], platform == "linux")

    def test_spicy_lyrics_does_not_claim_native_service_support(self):
        pkg = market.collect(
            {"kind": "extension", "name": "Spicy Lyrics", "main": "loader.mjs"},
            "Spikerko/spicy-lyrics",
            "1" * 40,
            lambda _: b"export {}",
        )
        meta = market.stage(self.store, pkg)
        result = native.page(self.store, None, {"op": "review", "ticket": meta["ticket"]})
        self.assertIn("unverified", result["rows"][1]["detail"])
        action = result["rows"][0]["actions"][0]
        self.assertEqual(action["label"], "Install & restart")
        self.assertTrue(native.page(self.store, None, action)["restart"])
        rows = native.installed(self.store, runtime={})["rows"]
        self.assertNotIn("native-lyrics", [b["op"] for b in rows[0]["actions"]])
        self.assertEqual(webhost.entry(self.store, "spicy-lyrics")[0]["content"]["main"], "export {}")

    def test_normalized_palette(self):
        data = b"[A]\nmain = 12, 34, 56\ntext = #eef\nbutton = 1D1D1D;\n"
        self.assertEqual(
            themes.schemes(data)["A"], {"main": "#0c2238", "text": "#eeeeff", "button": "#1d1d1d"}
        )
        data = b"[DEFAULT]\ntext=fff\n[2025]\nmain=abc\n[2024]\nmain=def\n[2025]\nbutton=123"
        (self.root / "color.ini").write_bytes(data)
        key = market.install_source(str(self.root)).save(self.store)
        themes.select(self.store, key)
        colors, _ = themes.palette(self.store, self.store.read())
        self.assertEqual(
            (colors["main"], colors["button"], colors["text"]), ("#aabbcc", "#112233", "#ffffff")
        )

    def test_publisher_storage_isolation(self):
        code = """
        const storage = Spicetify.LocalStorage;
        if (storage.clear) throw Error("unexpected clear");
        Spicetify.showNotification(storage.get("value") || "empty");
        storage.set("value", "saved");
        """
        for source, expected in (("one/clock", "empty"), ("one/clock", "saved"), ("two/clock", "empty")):
            try:
                plugin = engine.Extension(self.store, "clock", code, {}, source=source)
            except ImportError:
                self.skipTest("quickjs-ng not installed")
            self.assertEqual(plugin.step({})["note"], expected)

    def test_player_shortcuts_and_context(self):
        code = """
        const {Player,Keyboard,ContextMenu}=Spicetify;
        if(Player.data?.item.uri) throw Error("idle item");
        Keyboard.registerShortcut({key:"p",ctrl:true},()=>Player.seek(.5));
        Keyboard.changeShortcut("ctrl+p","ctrl+o");
        new ContextMenu.Item("Play this",uris=>Player.playUri(uris[0]),uris=>uris.length===1).register();
        """
        try:
            runtime = engine.Extension(self.store, "x", code, {}, source="example/x")
        except ImportError:
            self.skipTest("quickjs-ng not installed")
        state = {
            "title": "Track",
            "uri": "spotify:track:abc",
            "playing": True,
            "duration": 225000,
            "position": 112500,
        }
        idle = runtime.step({})
        self.assertEqual(idle["labels"], ["ctrl+o"])
        result = runtime.step(state, idle["controls"][0])
        self.assertEqual(result["commands"], [])
        self.assertIn("Controls changed", result["note"])
        self.assertEqual(result["labels"], ["Play this", "ctrl+o"])
        self.assertTrue(
            runtime.ctx.eval("Spicetify.Player.data.is_playing && !Spicetify.Player.data.is_paused")
        )
        self.assertEqual(runtime.ctx.eval("Spicetify.Player.data.position_as_of_timestamp"), 112500)
        self.assertEqual(runtime.ctx.eval("Spicetify.Player.formatTime(225000)"), "03:45")
        self.assertEqual(
            runtime.step(state, result["controls"][0])["commands"],
            [{"action": "play-uri", "value": "spotify:track:abc"}],
        )
        self.assertEqual(
            runtime.step(state, result["controls"][1])["commands"], [{"action": "seek-to", "value": 113}]
        )
        runtime.ctx.eval('Spicetify.Keyboard._deregisterShortcut("ctrl+o")')
        self.assertEqual(runtime.step(state)["labels"], ["Play this"])
        self.assertEqual(runtime.step({})["labels"], [])

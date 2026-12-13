# SPDX-License-Identifier: GPL-3.0-only
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aquatune import clients, engine, market, native, panel, themes, webhost
from aquatune.core import Error, Store


class Compatibility(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.store = Store(self.root)

    def test_start_page_in_player(self):
        args = SimpleNamespace(spotifast_bin="spotifast")
        with (
            patch("subprocess.run", return_value=SimpleNamespace(returncode=0)) as show,
            patch("webbrowser.open") as browser,
        ):
            panel.desktop(self.store, args)
            self.assertEqual(show.call_args.args[0], ["spotifast", "show"])
            self.assertTrue((self.root / "open-marketplace").is_file())
            browser.assert_not_called()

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
        rows = native.installed(self.store, runtime={})["rows"]
        self.assertIn("web", [a["op"] for a in rows[0]["actions"]])

    def test_spicy_lyrics_does_not_claim_native_service_support(self):
        pkg = market.collect(
            {"kind": "extension", "name": "Spicy Lyrics", "main": "loader.mjs"},
            "Spikerko/spicy-lyrics",
            "1" * 40,
            lambda _: b"export {}",
        )
        meta = market.stage(self.store, pkg)
        result = native.page(self.store, None, {"op": "review", "ticket": meta["ticket"]})
        self.assertIn("cannot connect", result["rows"][0]["detail"])
        result = native.page(self.store, None, {"op": "install", "ticket": meta["ticket"]})
        self.assertFalse(result.get("restart"))
        self.assertIn("Unavailable in Spotifast", result["rows"][0]["detail"])
        self.assertIn("native-lyrics", [b["op"] for b in result["rows"][0]["actions"]])
        with self.assertRaises(Error):
            webhost.entry(self.store, "spicy-lyrics")

    def test_schemes_and_css_lifetime(self):
        data = b"[A]\nmain = 12, 34, 56\ntext = #eef\nbutton = 1D1D1D;\n"
        self.assertEqual(
            themes.schemes(data)["A"], {"main": "#0c2238", "text": "#eeeeff", "button": "#1d1d1d"}
        )
        (self.root / "color.ini").write_bytes(data)
        (self.root / "user.css").write_text(".unique-from-test {opacity:0}")
        key = market.install_source(str(self.root)).save(self.store)
        themes.select(self.store, key)
        assets = clients.assets(self.store, self.store.read())
        self.assertNotIn(b".unique-from-test", assets["aquatune.css"])
        self.assertIn(b".unique-from-test", assets["aquatune.js"])

    def test_player_shortcuts_and_context(self):
        code = """
        const {Player,Keyboard,ContextMenu}=Spicetify;
        if(Player.data?.item.uri) throw Error("idle item");
        Keyboard.registerShortcut({key:"p",ctrl:true},()=>Player.seek(.5));
        Keyboard.changeShortcut("ctrl+p","ctrl+o");
        new ContextMenu.Item("Play this",uris=>Player.playUri(uris[0]),uris=>uris.length===1).register();
        """
        try:
            runtime = engine.Extension(self.store, "x", code, {})
        except ImportError:
            self.skipTest("quickjs-ng not installed")
        state = {
            "title": "Track",
            "uri": "spotify:track:abc",
            "playing": True,
            "duration": 225000,
            "position": 112500,
        }
        result = runtime.step(state)
        self.assertEqual(result["labels"], ["Play this", "ctrl+o"])
        self.assertTrue(
            runtime.ctx.eval("Spicetify.Player.data.is_playing && !Spicetify.Player.data.is_paused")
        )
        self.assertEqual(runtime.ctx.eval("Spicetify.Player.data.position_as_of_timestamp"), 112500)
        self.assertEqual(runtime.ctx.eval("Spicetify.Player.formatTime(225000)"), "03:45")
        self.assertEqual(runtime.step(state, 1)["commands"], [{"action": "seek-to", "value": 113}])
        runtime.ctx.eval('Spicetify.Keyboard._deregisterShortcut("ctrl+o")')
        self.assertEqual(runtime.step(state)["labels"], ["Play this"])
        self.assertEqual(runtime.step({})["labels"], [])

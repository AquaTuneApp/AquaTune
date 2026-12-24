# SPDX-License-Identifier: GPL-3.0-only
import sys
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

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

    @patch.object(sys, "platform", "linux")
    def test_web_launch_rechecks_the_selected_package_in_the_child(self):
        pkg = market.collect(market.direct("clock.mjs"), "demo/clock", None, lambda _: b"export {}")
        key = pkg.save(self.store)
        self.store.change(key, "enable")
        action = next(
            a for a in native.installed(self.store, runtime={})["rows"][0]["actions"] if a["op"] == "web"
        )
        args = SimpleNamespace(spotifast_bin="spotifast", spotifast_config=self.root)
        with (
            patch.object(webhost, "bindings"),
            patch.object(native.subprocess, "Popen") as launch,
            patch.object(engine, "runtime_query", return_value={}),
        ):
            native.page(self.store, args, action)
        command = launch.call_args.args[0]
        from aquatune.__main__ import parser

        child = parser().parse_args(command[2:])
        self.assertEqual(child.identity, action["identity"])
        with self.store.edit() as profile:
            profile["items"][key]["files"]["main"] = self.store.put(b"export default 1")
        with patch.object(webhost, "bindings") as load, self.assertRaisesRegex(Error, "Package changed"):
            webhost.run(self.store, child)
        load.assert_not_called()

    def test_web_host_reports_command_failures_and_stops_on_revocation(self):
        try:
            import quickjs
        except ImportError:
            self.skipTest("quickjs-ng not installed")
        pkg = market.collect(market.direct("clock.js"), "demo/clock", None, lambda _: b"void 0")
        key = pkg.save(self.store, enable=True)
        args = SimpleNamespace(id=key, owner=None, spotifast_bin="fixture")
        glib, gtk, webkit = MagicMock(), MagicMock(), MagicMock()
        manager = webkit.UserContentManager.new.return_value
        view = webkit.WebView.return_value
        signals = {}
        manager.connect.side_effect = view.connect.side_effect = signals.__setitem__
        glib.idle_add.side_effect = lambda fn, *args: fn(*args)
        js = quickjs.Context()
        js.eval("""
            const notice = {}, document = {getElementById: id => id === 'notice' ? notice : null};
            const window = {updatePlayer: state => window.position = state.position};
        """)

        def submit(fn, *args):
            result = Future()
            result.set_result(fn(*args))
            return result

        def start():
            view.get_uri.return_value = view.load_html.call_args.args[1]
            signals["load-changed"](view, webkit.LoadEvent.FINISHED)
            return glib.timeout_add.call_args.args[1]

        def exercise():
            tick = start()
            self.assertTrue(tick())
            view.evaluate_javascript.side_effect = lambda code, *_: js.eval(code)
            value = MagicMock()
            value.to_string.return_value = '{"action":"seek-to","value":25}'
            for _ in range(13):
                signals["script-message-received::player"](manager, value)
            self.assertIn("queue is full", js.eval("notice.textContent"))
            player.control.side_effect = Error("Seek rejected")
            self.assertTrue(tick())
            self.assertEqual(js.eval("notice.textContent"), "Seek rejected")
            self.assertEqual(js.eval("window.position"), 35000)
            player.control.reset_mock()
            player.control.side_effect = lambda *_: self.store.change(key, "disable")
            self.assertFalse(tick())
            player.control.assert_called_once_with("seek-to", 25)

        def revoke_during_read():
            self.store.change(key, "remove")
            return {"position": 42000}

        def open_revoked():
            tick = start()
            self.assertFalse(tick())

        with (
            patch.object(webhost, "bindings", return_value=(glib, gtk, webkit)),
            patch.object(webhost, "ThreadPoolExecutor") as executor,
            patch.object(webhost, "Player") as fixture,
        ):
            executor.return_value.submit.side_effect = submit
            player = fixture.return_value
            player.read.return_value = {"position": 35000}
            loop = glib.MainLoop.return_value
            loop.run.side_effect = exercise
            webhost.run(self.store, args)
            self.store.change(key, "enable")
            view.evaluate_javascript.reset_mock()
            player.read.side_effect = revoke_during_read
            loop.run.side_effect = open_revoked
            webhost.run(self.store, args)
            view.evaluate_javascript.assert_not_called()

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

    def test_native_palette_does_not_need_browser_css(self):
        pkg = market.collect(
            {"name": "Aqua", "kind": "theme", "schemes": "color.ini", "usercss": "user.css"},
            "demo/palette",
            "d" * 40,
            lambda file: b"[Ocean]\nmain=024" if file == "color.ini" else b"body{}",
        )
        key = pkg.save(self.store)
        css = self.store.read()["items"][key]["files"]["usercss"]
        (self.root / "files" / css).unlink()
        themes.select(self.store, key)
        self.assertEqual(themes.palette(self.store, self.store.read())["main"], "#002244")

    def test_normalized_palette(self):
        data = b"[A]\nmain = 12, 34, 56\ntext = #eef\nbutton = 1D1D1D;\n"
        self.assertEqual(
            themes.schemes(data)["A"], {"main": "#0c2238", "text": "#eeeeff", "button": "#1d1d1d"}
        )
        data = b"[DEFAULT]\ntext=fff\n[2025]\nmain=abc\n[2024]\nmain=def\n[2025]\nbutton=123"
        (self.root / "color.ini").write_bytes(data)
        key = market.install_source(str(self.root)).save(self.store)
        themes.select(self.store, key)
        colors = themes.palette(self.store, self.store.read())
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

    def test_native_context_filters_groups_and_children_on_track_changes(self):
        code = """
        const {ContextMenu, Player, URI} = Spicetify;
        const child = new ContextMenu.Item("Track", uris => Player.playUri(uris[0]),
            uris => URI.isTrack(uris[0]));
        const group = new ContextMenu.SubMenu("More", [child], uris => !uris[0].endsWith(":hidden"));
        group.register();
        """
        try:
            plugin = engine.Extension(self.store, "x", code, {}, source="example/x")
        except ImportError:
            self.skipTest("quickjs-ng not installed")
        state = {"title": "Track", "uri": "spotify:track:abc"}
        first = plugin.step(state)
        self.assertEqual(first["labels"], ["Track"])
        changed = plugin.step({**state, "uri": "spotify:episode:abc"}, first["controls"][0])
        self.assertEqual(changed["labels"], [])
        self.assertEqual(changed["commands"], [])
        self.assertEqual(plugin.step({**state, "uri": "spotify:track:hidden"})["labels"], [])
        again = plugin.step(state)
        self.assertEqual(
            plugin.step(state, again["controls"][0])["commands"],
            [{"action": "play-uri", "value": "spotify:track:abc"}],
        )

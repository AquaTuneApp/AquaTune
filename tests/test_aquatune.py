# SPDX-License-Identifier: GPL-3.0-only
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from aquatune import clients, develop, engine, market, native, panel, player, themes
from aquatune.__main__ import execute, parser
from aquatune.core import Error, Store, digest, encode, read_json, write


class Project(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        self.store = Store(self.path / "home")
        self.fast = self.path / "spotifast"
        self.settings = self.fast / "settings.json"
        self.apps = self.path / "spotify" / "Apps"
        self.apps.mkdir(parents=True)
        self.args = parser().parse_args(
            ["--home", str(self.store.root), "--spotifast-config", str(self.fast), "ui"]
        )
        self.script = self.path / "Test.js"
        self.script.write_bytes(b"Spicetify.Player.pause();")

    def local(self):
        return market.install_source(str(self.script))

    def test_stage_integrity(self):
        key = self.local().save(self.store)
        self.assertEqual(list(self.store.enabled(self.store.read())), [])
        self.store.change(key, "enable")
        self.assertEqual(list(self.store.enabled(self.store.read())), [(key, self.script.read_text())])
        (self.store.root / "files" / digest(self.script.read_bytes())).write_bytes(b"changed")
        with self.assertRaises(Error):
            list(self.store.enabled(self.store.read()))

    def test_duplicate_and_removal(self):
        key = self.local().save(self.store)
        with self.assertRaises(Error):
            self.local().save(self.store)
        self.store.change(key, "remove")
        self.assertFalse(self.store.read()["items"])

    def test_manifest_array(self):
        manifest = [{"name": "First", "main": "first.js"}, {"name": "Use this", "main": "./Test.js"}]
        dest = self.path / "manifest.json"
        write(dest, encode(manifest))
        with self.assertRaisesRegex(Error, "--name"):
            market.install_source(str(dest))
        self.assertEqual(market.install_source(str(dest), "Use this").files, self.local().files)

    def test_manifest_paths(self):
        for bad in (
            "/etc/file.js",
            "../file.js",
            "a/../../b.js",
            "a\\b.js",
            "C:/b.js",
            "https://evil.test/p.js",
            "%2e%2e/x.js",
        ):
            with self.subTest(bad=bad), self.assertRaises(Error):
                market.relative(bad)
        sub = self.path / "project"
        sub.mkdir()
        (sub / "link.js").symlink_to(self.script)
        with self.assertRaises(Error):
            market.local(sub.resolve(), "link.js")

    def test_pin_branch_and_digest(self):
        def get(url):
            if "/commits?" in url:
                return encode([{"sha": ("a" if "HEAD" in url else "b") * 40}])
            if url.endswith("/manifest.json"):
                return encode({"name": "Star", "branch": "published", "main": "dist/star.mjs"})
            self.assertIn("b" * 40 + "/dist/star.mjs", url)
            return b"export {}"

        with patch.object(market, "download", side_effect=get):
            pkg = market.remote("octo/project")
            self.assertTrue(pkg.meta["module"])
            self.assertEqual(pkg.meta["files"]["main"], digest(b"export {}"))
            self.assertEqual(pkg.meta["revision"], "b" * 40)

    def test_remote_urls(self):
        with patch.object(market, "download", return_value=b"hello"):
            for link in ("github.com/octo/project/blob/", "raw.githubusercontent.com/octo/project/"):
                result = market.install_source("https://" + link + "a" * 40 + "/main.js")
                self.assertEqual(result.files["main"], b"hello")
            with self.assertRaises(Error):
                market.install_source("https://example.org/evil.js")
            with self.assertRaises(Error):
                market.collect(
                    {"main": "https://external.invalid/test.js", "kind": "extension", "name": "x"},
                    "octo/project",
                    "a" * 40,
                    lambda _: b"",
                )

    def test_two_phase_install(self):
        with patch.object(market, "remote", return_value=self.local()):
            prompt = native.page(
                self.store,
                self.args,
                {"op": "download", "repo": "octo/project", "name": "Test", "revision": "a" * 40},
            )
        self.assertTrue(prompt["prompt"])
        self.assertFalse(self.store.read()["items"])
        self.assertTrue(self.store.read()["downloads"])
        page = native.installed(self.store)
        review = native.page(self.store, self.args, page["rows"][0]["actions"][0])
        self.assertEqual(prompt, review)
        action = prompt["rows"][0]["actions"][0]
        self.assertTrue(native.page(self.store, self.args, action)["restart"])
        self.assertTrue(self.store.read()["items"]["test"]["enabled"])
        self.assertFalse(self.store.read()["downloads"])
        with self.assertRaises(Error):
            market.finish(self.store, action["ticket"])

    def test_download_tampering(self):
        item = market.stage(self.store, self.local())
        (self.store.root / "files" / item["files"]["main"]).write_bytes(b"other")
        with self.assertRaises(Error):
            market.finish(self.store, item["ticket"], True)
        self.assertFalse(self.store.read()["items"])

    def test_scaffolds_and_package(self):
        for kind in ("extension", "theme"):
            root = self.path / kind
            with redirect_stdout(io.StringIO()):
                develop.create(kind, root)
                develop.check(root, pack=True)
            self.assertEqual(market.install_source(str(root)).meta["kind"], kind)
            with ZipFile(self.path / (kind + ".zip")) as archive:
                self.assertIn("manifest.json", archive.namelist())
                self.assertIsNone(archive.testzip())
            with self.assertRaises(Error):
                develop.create(kind, root)

    def test_spicetify_import(self):
        root = self.path / "spicetify"
        write(
            root / "config-xpui.ini",
            b"[AdditionalOptions]\nextensions = active.js\n[Setting]\ncurrent_theme = Coral\n",
        )
        write(root / "Extensions" / "active.js", b"// active")
        write(root / "Themes" / "Coral" / "color.ini", b"[Pink]\nmain = #FCD\nbutton=255, 94, 110\n")
        args = parser().parse_args(["--home", str(self.store.root), "import", str(root)])
        with redirect_stdout(io.StringIO()):
            execute(args)
        p = self.store.read()
        self.assertEqual(set(p["items"]), {"active", "coral"})
        self.assertFalse(p["items"]["active"]["enabled"])
        themes.select(self.store, "coral", "Pink")
        colors, _ = themes.palette(self.store, self.store.read())
        self.assertEqual(colors["button"], "#ff5e6e")
        self.assertEqual(themes.spotifast(colors)["base"], "light")
        self.assertIn("--spice-rgb-button:255,94,110", themes.spotify(colors, ""))
        with self.assertRaises(Error):
            themes.select(self.store, "coral", "Unknown")
        self.assertEqual(self.store.read()["scheme"], "Pink")

    def test_invalid_theme(self):
        for data in (b"", b"[One]\nmain=;url(bad)", b"[two]\ntext=999,999,999"):
            with self.assertRaises(Error):
                themes.schemes(data)

    def test_fast_preserves_preferences(self):
        original = {"custom_theme": "Previous.json", "custom_theme_cache": {"value": 123}, "volume": 36}
        write(self.settings, encode(original))
        palette = self.fast / "themes" / "AquaTune.json"
        write(palette, b"old")
        for cmd in ("backup", "apply", "apply"):
            clients.fast(self.store, self.fast, cmd)
        self.assertEqual(read_json(self.settings)["custom_theme"], "AquaTune.json")
        write(self.settings, encode({**read_json(self.settings), "volume": 50}))
        clients.fast(self.store, self.fast, "restore")
        self.assertEqual(read_json(self.settings), {**original, "volume": 50})
        self.assertEqual(palette.read_bytes(), b"old")

    def test_fast_rejects_modified_theme(self):
        write(self.settings, b"{}")
        path = Path(clients.fast(self.store, self.fast, "apply"))
        write(path, b"manually edited")
        with self.assertRaises(Error):
            clients.fast(self.store, self.fast, "restore")

    def test_install_includes_marketplace_and_respects_running_client(self):
        path = self.apps / "xpui.spa"
        with ZipFile(path, "w") as z:
            z.writestr("index.html", "<body>player</body>")
        original = path.read_bytes()
        with patch.object(clients, "running", return_value=True):
            self.assertIn("Quit", clients.setup(self.store, self.apps))
        self.assertEqual(original, path.read_bytes())
        with patch.object(clients, "running", return_value=False):
            self.assertIn("ready", clients.setup(self.store, self.apps))
            clients.setup(self.store, self.apps)
        with ZipFile(path) as z:
            self.assertEqual(z.read("index.html").count(clients.MARKER), 1)
            self.assertIn(b"aquatune-marketplace", z.read("aquatune.js"))
        clients.spotify(self.store, self.apps, "restore")
        self.assertEqual(original, path.read_bytes())

    def test_spotify_archive(self):
        self.local().save(self.store, enable=True)
        path = self.apps / "xpui.spa"
        with ZipFile(path, "w") as z:
            z.writestr("index.html", "<html><body>player</body></html>")
            z.writestr("other", b"untouched")
        original = path.read_bytes()
        for cmd in ("backup", "apply", "apply"):
            clients.spotify(self.store, self.apps, cmd)
        with ZipFile(path) as z:
            self.assertEqual(z.read("index.html").count(clients.MARKER), 1)
            self.assertEqual(z.read("other"), b"untouched")
            self.assertIn(b"aquatune-marketplace", z.read("aquatune.js"))
            self.assertIn(b"Spicetify.Player.pause", z.read("aquatune.js"))
            self.assertNotIn(b"127.0.0.1", z.read("aquatune.js"))
            self.assertIn(b"Continue browsing", z.read("aquatune-ui.js"))
            self.assertNotIn(b"aquatune-ui.js", z.read("index.html"))
        clients.spotify(self.store, self.apps, "restore")
        self.assertEqual(original, path.read_bytes())

    def test_unpacked_upgrade_protection(self):
        root = self.apps / "xpui"
        index = root / "index.html"
        write(index, b"<BODY>old</BODY>")
        clients.spotify(self.store, self.apps, "apply")
        self.assertTrue((root / "aquatune.js").exists())
        write(index, b"<body>client update</body>")
        with self.assertRaisesRegex(Error, "updated"):
            clients.spotify(self.store, self.apps, "restore")
        self.assertEqual(index.read_bytes(), b"<body>client update</body>")

    def test_unpacked_exact_restore(self):
        root = self.apps / "xpui"
        index = root / "index.html"
        original = b"<body>player</body>"
        write(index, original)
        for action in ("apply", "restore"):
            clients.spotify(self.store, self.apps, action)
        self.assertEqual(index.read_bytes(), original)
        self.assertEqual(list(root.iterdir()), [index])

    def test_panel_request_origin(self):
        httpd = panel.server(self.store, self.args)
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        origin = "http://" + httpd.host
        good = {"Origin": origin, "X-AquaTune": httpd.token, "Content-Type": "application/json"}
        for wrong in ({"Origin": "null"}, {"X-AquaTune": "wrong"}, {"Host": "attacker.test"}):
            with self.assertRaises(HTTPError) as err:
                urlopen(Request(origin + "/api/profile", b"{}", {**good, **wrong}), timeout=3)
            self.assertEqual(err.exception.code, 403)
            err.exception.close()
        with urlopen(Request(origin + "/api/profile", b"{}", good), timeout=3) as result:
            self.assertEqual(json.load(result)["theme"], "lagoon")

    def test_player_actions(self):
        self.assertEqual(player.command("seek-to", 30), ["seek-to", "30"])
        self.assertEqual(player.command("shuffle", "off"), ["shuffle", "off"])
        for action, value in (
            ("volume", 101),
            ("volume", True),
            ("seek-to", -1),
            ("play-uri", "--help"),
            ("devices", None),
            ("open", None),
        ):
            with self.assertRaises(Error):
                player.command(action, value)

    def test_player_metadata(self):
        self.assertFalse(player.parse("stopped\n")["playing"])
        parsed = player.parse(
            "playing\tTrack\tArtist\tAlbum\t1500\t30000\t59\toff\tcontext\tart\tyes\tDevice\n"
        )
        self.assertEqual(parsed["volume"], 0.59)
        self.assertTrue(parsed["saved"])
        self.assertEqual(parsed["duration"], 30000)

    def test_engine_control(self):
        state = {"title": "Song", "playing": True, "duration": 120000, "position": 30000}
        try:
            runtime = engine.Extension(
                self.store,
                "test",
                'new Spicetify.Playbar.Button("Half", "play", () => Spicetify.Player.seek(0.5))',
                state,
            )
        except ImportError:
            self.skipTest("quickjs-ng optional")
        self.assertEqual(runtime.step(state)["labels"], ["Half"])
        self.assertEqual(runtime.step(state, 0)["commands"], [{"action": "seek-to", "value": 60}])


if __name__ == "__main__":
    unittest.main()

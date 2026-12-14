# SPDX-License-Identifier: GPL-3.0-only
import hashlib
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import call, patch
from zipfile import ZipFile

from aquatune import clients, core, develop, engine, market, native, player, runtime, themes, windows
from aquatune.__main__ import execute, main, parser
from aquatune.core import Error, Store, encode, read_json, write


class Project(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        self.store = Store(self.path / "home")
        running = patch.object(clients, "running", return_value=False)
        self.running = running.start()
        self.addCleanup(running.stop)
        private = patch.object(windows, "private_path", return_value=True)
        private.start()
        self.addCleanup(private.stop)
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

    def cli(self, *command):
        args = [
            "--home",
            str(self.store.root),
            "--spotify-path",
            str(self.apps),
            "--spotifast-config",
            str(self.fast),
            *command,
        ]
        with redirect_stdout(io.StringIO()) as output:
            execute(parser().parse_args(args))
        return output.getvalue()

    def test_install_checks_every_supplied_digest_before_enabling(self):
        self.cli("install", str(self.script))
        before = self.store.read()
        self.script.write_bytes(b"Spicetify.Player.next();")
        command = ("install", str(self.script), "--replace", "--enable", "--sha256")
        for supplied in ("", "abc", "g" * 64, "0" * 64):
            with self.subTest(supplied=supplied), self.assertRaisesRegex(Error, "SHA-256"):
                self.cli(*command, supplied)
            self.assertEqual(self.store.read(), before)
        expected = hashlib.sha256(self.script.read_bytes()).hexdigest()
        self.cli(*command, expected.upper())
        item = self.store.read()["items"]["test"]
        self.assertTrue(item["enabled"])
        self.assertEqual(item["files"]["main"], expected)

    def test_refresh_requires_spotify_backup(self):
        write(self.settings, b"{}")
        index = self.apps / "xpui/index.html"
        write(index, b"<body>original</body>")
        with self.assertRaisesRegex(Error, "--refresh"):
            self.cli("backup", "spotifast", "--refresh")
        self.assertFalse(self.store.root.exists())
        self.cli("backup", "spotifast")
        self.assertTrue(clients.record(self.store, "spotifast", self.fast).is_file())
        for target in ("spotify", "both"):
            updated = f"<body>{target}</body>".encode()
            write(index, updated)
            self.cli("backup", target, "--refresh")
            record = read_json(clients.record(self.store, "spotify", index))
            self.assertEqual(self.store.get(record["original"]), updated)

    def test_scheme_requires_theme_selection(self):
        for scheme in ("Night", ""):
            with self.subTest(scheme=scheme), self.assertRaisesRegex(Error, "--scheme"):
                self.cli("theme", "--scheme", scheme)
        self.assertFalse(self.store.path.exists())
        write(self.path / "Ocean/color.ini", b"[Day]\nmain=abc\n[Night]\nmain=123")
        self.cli("install", str(self.path / "Ocean"))
        self.cli("theme", "ocean", "--scheme", "Night")
        self.assertIn("Selected: ocean Night", self.cli("theme"))
        before = self.store.read()
        for key in ("ocean", "paper"):
            with self.subTest(key=key), self.assertRaises(Error):
                self.cli("theme", key, "--scheme", "")
            self.assertEqual(self.store.read(), before)
        self.cli("theme", "ocean")
        self.assertEqual(runtime.config(self.store.read())["color_scheme"], "Day")

    def test_stage_integrity(self):
        key = self.local().save(self.store)
        self.assertFalse(self.store.read()["items"][key]["enabled"])
        self.store.change(key, "enable")
        self.assertTrue(self.store.read()["items"][key]["enabled"])
        expected = hashlib.sha256(self.script.read_bytes()).hexdigest()
        blob = self.store.root / "files" / expected
        blob.write_bytes(b"changed")
        with self.assertRaises(Error):
            self.store.get(expected)
        self.local().save(self.store, replace=True)
        self.assertEqual(blob.read_bytes(), self.script.read_bytes())
        blob.write_bytes(b"changed again")
        market.stage(self.store, self.local())
        self.assertEqual(blob.read_bytes(), self.script.read_bytes())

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
        self.assertEqual(
            market.install_source(str(dest), "Use this").files, {"main": self.script.read_bytes()}
        )

    def test_install_selects_same_name_by_type_across_manifest_sources(self):
        revision = "f" * 40
        root = self.path / "clock"
        raw = f"https://raw.githubusercontent.com/octo/set/{revision}/"
        manifest = encode(
            [{"name": "Clock", "main": "clock.js"}, {"name": "Clock", "schemes": "color.ini"}]
        )
        files = {"manifest.json": manifest, "clock.js": b"void 0", "color.ini": b"[Day]\nmain=123"}
        for name, data in files.items():
            write(root / name, data)
        responses = {raw + name: data for name, data in files.items()}
        responses["https://api.github.com/repos/octo/set/commits?sha=HEAD&per_page=1"] = encode(
            [{"sha": revision}]
        )
        with patch.object(market, "download", side_effect=responses.__getitem__):
            for source in (
                str(root),
                str(root / "manifest.json"),
                "octo/set",
                "https://github.com/octo/set",
                f"https://github.com/octo/set/blob/{revision}/manifest.json",
                raw + "manifest.json",
            ):
                with self.subTest(source=source):
                    with self.assertRaisesRegex(Error, "--type"):
                        self.cli("install", source, "--name", "Clock")
                    self.cli("install", source, "--type", "theme", "--replace")
                    self.assertEqual(self.store.read()["items"]["clock"]["schemes"], ["Day"])
                    self.cli("install", source, "--type", "extension", "--name", "clock", "--replace")
                    self.assertEqual(self.store.read()["items"]["clock"]["kind"], "extension")

    def test_install_rejects_ignored_options_and_non_manifest_files(self):
        theme = self.path / "Coral"
        write(theme / "color.ini", b"[Pink]\nmain=abc")
        module = self.path / "other.mjs"
        write(module, b"export {}")
        metadata = self.path / "package.json"
        write(metadata, encode({"name": "Other", "main": self.script.name}))
        with self.assertRaisesRegex(Error, "manifest.json"):
            self.cli("install", str(metadata), "--enable")
        for path in (theme, theme / "color.ini"):
            with self.assertRaisesRegex(Error, "--enable"):
                self.cli("install", str(path), "--enable")
        sha = "1" * 40
        with patch.object(market, "download", side_effect=AssertionError):
            for source in (
                str(self.script),
                str(module),
                str(theme),
                str(theme / "color.ini"),
                f"https://github.com/octo/set/blob/{sha}/other.js",
                f"https://raw.githubusercontent.com/octo/set/{sha}/other.mjs",
            ):
                for name in ("Clock", ""):
                    with self.subTest(source=source, name=name), self.assertRaisesRegex(Error, "--name"):
                        self.cli("install", source, "--name", name)
        self.assertFalse(self.store.root.exists())
        write(theme / "manifest.json", encode({"name": "Coral", "schemes": "color.ini"}))
        self.cli("install", str(theme))
        self.cli("theme", "coral")
        before = self.store.read()
        with self.assertRaisesRegex(Error, "--enable"):
            self.cli("install", str(theme), "--replace", "--enable")
        self.assertEqual(self.store.read(), before)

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
        api = "https://api.github.com/repos/octo/project/commits"
        raw = "https://raw.githubusercontent.com/octo/project/"
        responses = {
            api + "?sha=HEAD&per_page=1": encode([{"sha": "a" * 40}]),
            raw + "a" * 40 + "/manifest.json": encode(
                {"name": "Star", "branch": "published", "main": "dist/star.mjs"}
            ),
            api + "?sha=published&per_page=1": encode([{"sha": "b" * 40}]),
            raw + "b" * 40 + "/dist/star.mjs": b"export {}",
        }
        with patch.object(market, "download", side_effect=responses.__getitem__) as fetch:
            pkg = market.remote("octo/project")
        self.assertEqual(fetch.call_args_list, [call(url) for url in responses])
        self.assertTrue(pkg.meta["module"])
        self.assertEqual(pkg.meta["files"]["main"], hashlib.sha256(b"export {}").hexdigest())
        self.assertEqual(pkg.meta["revision"], "b" * 40)

    def test_remote_urls(self):
        revision = "a" * 40
        api = "https://api.github.com/repos/octo/project/"
        lookup = api + "git/matching-refs/"
        resolve = api + "commits?sha=refs%2Fheads%2Fmain&per_page=1"
        raw = "https://raw.githubusercontent.com/octo/project/" + revision + "/dist/main.js"
        responses = {
            resolve: encode([{"sha": revision}]),
            raw: b"const main = 1",
            lookup + "heads/main": encode([{"ref": "refs/heads/main"}]),
            lookup + "tags/main": encode([]),
        }
        for link in ("github.com/octo/project/blob/", "raw.githubusercontent.com/octo/project/"):
            for ref in (revision, "refs/heads/main", "main"):
                with (
                    self.subTest(link=link, ref=ref),
                    patch.object(market, "download", side_effect=responses.__getitem__) as fetch,
                ):
                    result = market.install_source("https://" + link + ref + "/dist/main.js")
                    self.assertEqual(result.files["main"], b"const main = 1")
                    self.assertEqual(result.meta["revision"], revision)
                    expected = []
                    if ref != revision:
                        expected.append(call(lookup + "heads/main"))
                        if ref == "main":
                            expected.append(call(lookup + "tags/main"))
                        expected.append(call(resolve))
                    expected.append(call(raw))
                    self.assertEqual(fetch.call_args_list, expected)
        with patch.object(market, "download", side_effect=AssertionError):
            with self.assertRaises(Error):
                market.install_source("https://example.org/evil.js")
            for field in ("main", "schemes", "usercss"):
                kind = "extension" if field == "main" else "theme"
                entry = {"kind": kind, "name": "x", "schemes": "color.ini"}
                suffix = {"main": "js", "schemes": "ini", "usercss": "css"}[field]
                entry[field] = "https://octo.github.io/project/file." + suffix
                with self.subTest(field=field), self.assertRaises(Error):
                    market.collect(entry, "octo/project", revision, lambda _: b"[A]\nmain=fff")

    def test_file_branch_with_slashes_and_tag_ambiguity(self):
        base = "https://github.com/octo/project/blob/"
        prefix = "https://api.github.com/repos/octo/project/"
        lookup = prefix + "git/matching-refs/"
        sha = "1" * 40
        responses = {
            lookup + "heads/feature": encode([{"ref": "refs/heads/feature/aquatune"}]),
            lookup + "tags/feature": encode([{"ref": "refs/tags/feature"}]),
            prefix + "commits?sha=refs%2Fheads%2Ffeature%2Faquatune&per_page=1": encode([{"sha": sha}]),
            "https://raw.githubusercontent.com/octo/project/" + sha + "/clock.js": b"void 0",
        }
        with patch.object(market, "download", side_effect=responses.__getitem__):
            url = "feature/aquatune/clock.js"
            self.assertEqual(market.install_source(base + "refs/heads/" + url).meta["revision"], sha)
            with self.assertRaisesRegex(Error, "ambiguous"):
                market.install_source(base + url)
            with self.assertRaisesRegex(Error, "conflicts"):
                market.install_source(base + "refs/heads/" + url, ref="main")

    def test_commit_pin_takes_priority_over_local_checkout(self):
        sha = "2" * 40
        raw = f"https://raw.githubusercontent.com/octo/project/{sha}/"
        responses = {
            raw + "manifest.json": encode({"name": "Pinned", "main": "clock.js"}),
            raw + "clock.js": b"void 0",
        }
        write(self.path / "octo/project/clock.js", b"void 1")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.path)
        with patch.object(market, "download", side_effect=responses.__getitem__):
            self.assertEqual(market.install_source("octo/project", ref=sha).files["main"], b"void 0")
            with self.assertRaisesRegex(Error, "requires a GitHub repository"):
                market.install_source("./octo/project/clock.js", ref=sha)

    def test_native_mixed_and_duplicate_manifests(self):
        sha = "d" * 40
        raw = "https://raw.githubusercontent.com/octo/set/" + sha + "/"
        extension = {"name": "Clock", "main": "clock.js"}
        theme = {"name": "Color", "schemes": "color.ini"}
        resources = {
            "https://api.github.com/repos/octo/set/commits?sha=HEAD&per_page=1": encode([{"sha": sha}]),
            raw + "manifest.json": encode([extension, theme]),
            raw + "color.ini": b"[Ocean]\nmain=123",
        }
        with patch.object(market, "download", side_effect=resources.__getitem__):
            search = {"op": "search", "kind": "theme"}
            with patch.object(market, "search", return_value=[]):
                page = native.page(self.store, self.args, {**search, "query": "sea", "page": 2})
                self.assertEqual((page["kind"], page["query"]), ("theme", "sea"))
            direct = {**search, "query": "octo/set"}
            result = native.page(self.store, self.args, direct)
            self.assertTrue(result["prompt"])
            self.assertEqual(result["rows"][0]["name"], "Color")
            self.assertEqual(result["rows"][0]["actions"][1]["op"], "back")
            market.remote("octo/set", kind="theme").save(self.store)
            self.assertEqual(native.page(self.store, self.args, direct)["kind"], "installed")
            resources[raw + "manifest.json"] = encode([extension])
            with self.assertRaisesRegex(Error, "No theme"):
                native.page(
                    self.store, self.args, {"op": "listing", "repo": "octo/set", "kind": "theme"}
                )
            resources[raw + "manifest.json"] = encode([extension, {"name": "clock", "main": "other.js"}])
            with self.assertRaisesRegex(Error, "Duplicate"):
                native.page(
                    self.store, self.args, {"op": "listing", "repo": "octo/set", "kind": "extension"}
                )
            with self.assertRaises(Error):
                market.remote("octo/set", "Clock")

    def test_two_phase_install(self):
        with patch.object(market, "remote", return_value=self.local()):
            prompt = native.page(
                self.store,
                self.args,
                {
                    "op": "download",
                    "kind": "extension",
                    "repo": "octo/project",
                    "name": "Test",
                    "revision": "a" * 40,
                },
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
            market.finish(self.store, item["ticket"])
        self.assertFalse(self.store.read()["items"])

    def test_cli_and_confirmed_download_use_same_non_builtin_id(self):
        script = self.path / "Lagoon.js"
        write(script, b"void 0")
        self.cli("install", str(script))
        self.assertFalse(self.store.read()["items"]["custom-lagoon"]["enabled"])
        meta = market.stage(self.store, market.install_source(str(script)))
        with self.assertRaisesRegex(Error, "already installed"):
            market.finish(self.store, meta["ticket"])
        self.cli("remove", "custom-lagoon")
        self.assertFalse(self.store.read()["items"])
        self.assertEqual(market.finish(self.store, meta["ticket"]), "custom-lagoon")
        profile = self.store.read()
        self.assertTrue(profile["items"]["custom-lagoon"]["enabled"])
        self.assertEqual(profile["theme"], "lagoon")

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

    def test_project_requires_unique_names_per_kind(self):
        root = self.path / "clock"
        manifest = root / "manifest.json"
        write(root / "clock.js", b"void 0")
        write(root / "color.ini", b"[Day]\nmain=123")
        extension = {"name": "Clock", "main": "clock.js"}
        theme = {"name": "Clock", "schemes": "color.ini"}
        archive = self.path / "clock.zip"
        for entry in (extension, theme):
            write(manifest, encode([entry, {**entry, "name": "clock"}]))
            for cmd in ("check", "pack"):
                with self.subTest(entry=entry, cmd=cmd), self.assertRaisesRegex(Error, "Duplicate"):
                    self.cli(cmd, str(root))
                self.assertFalse(archive.exists())
        write(manifest, encode([extension, theme]))
        self.cli("pack", str(root))
        with ZipFile(archive) as package:
            self.assertEqual(set(package.namelist()), {"manifest.json", "clock.js", "color.ini"})

    def test_project_rejects_malformed_siblings_before_packing(self):
        root = self.path / "timers"
        write(root / "clock.js", b"void 0")
        write(root / "color.ini", b"[Day]\nmain=123")
        clock = {"name": "Clock", "main": "clock.js"}
        timer = {"name": "Timer", "main": "clock.js"}
        theme = {"name": "Day", "schemes": "color.ini"}
        for invalid in (
            None,
            {"main": "clock.js"},
            {**timer, "name": "  "},
            {"name": "Timer"},
            {**timer, "main": "timer.jss"},
            {**timer, "aquatune": {"api": 2}},
            {**timer, "schemes": "color.ini"},
            {**timer, "preview": False},
            {**timer, "readme": "missing.md"},
            {**theme, "schemes": None},
            {**theme, "usercss": ""},
            {**theme, "usercss": "missing.css"},
            {**theme, "include": ["missing.js"]},
            {**theme, "include": ["clock.js"]},
            {**timer, "include": "missing.js"},
        ):
            write(root / "manifest.json", encode([clock, invalid]))
            for cmd in ("check", "pack"):
                with self.subTest(invalid=invalid, cmd=cmd), self.assertRaises(Error):
                    self.cli(cmd, str(root))
                self.assertFalse((self.path / "timers.zip").exists())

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
        colors = themes.palette(self.store, self.store.read())
        self.assertEqual(colors["button"], "#ff5e6e")
        self.assertEqual(themes.spotifast(colors)["base"], "light")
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
        self.running.return_value = True
        self.assertIn("Quit", clients.setup(self.store, self.apps))
        self.assertEqual(original, path.read_bytes())
        self.running.return_value = False
        self.assertIn("ready", clients.setup(self.store, self.apps))
        clients.setup(self.store, self.apps)
        self.assertNotEqual(original, path.read_bytes())
        clients.spotify(self.store, self.apps, "restore")
        self.assertEqual(original, path.read_bytes())

    def test_explicit_spotify_without_ui_defers_setup(self):
        with patch.dict(os.environ, AQUATUNE_SPOTIFY_PATH=str(self.apps.parent)):
            args = parser().parse_args(["--home", str(self.store.root), "setup"])
            with redirect_stdout(io.StringIO()) as output:
                execute(args)
            self.assertIn("not found", output.getvalue())
        self.assertIn("not found", self.cli("setup"))
        self.assertFalse(self.store.root.exists())
        archive = self.apps / "xpui.spa"
        write(archive, b"corrupt")
        with self.assertRaisesRegex(Error, "Invalid xpui"):
            self.cli("setup")
        self.assertEqual(archive.read_bytes(), b"corrupt")

    def test_spotify_starts_while_writing_the_staged_archive(self):
        target = self.apps / "xpui.spa"
        with ZipFile(target, "w") as archive:
            archive.writestr("index.html", "<body>player</body>")
        original = target.read_bytes()
        inode = target.stat().st_ino
        sync = os.fsync

        def start_after_sync(fd):
            sync(fd)
            if list(self.apps.glob(".aquatune-*")):
                self.running.return_value = True

        with patch.object(os, "fsync", side_effect=start_after_sync):
            self.assertIn("Spotify is open", self.cli("setup"))
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(target.stat().st_ino, inode)
        self.assertEqual(list(self.apps.iterdir()), [target])
        self.assertFalse(clients.record(self.store, "spotify", target).exists())

    def test_recheck_retained_files_after_guard(self):
        retained = self.path / "retained"
        record = self.path / "record"
        retained.write_bytes(b"original")
        changes = {
            retained: core.CheckedChange(b"original", core.fingerprint(retained)),
            record: b"done",
        }
        with self.assertRaisesRegex(Error, "File changed"):
            with core.replace_files(changes, lambda: retained.write_bytes(b"intervening edit")):
                self.fail("A stale record was accepted")
        self.assertFalse(record.exists())
        self.assertEqual(retained.read_bytes(), b"intervening edit")

    def test_fast_selection_rechecked_on_restore_and_late_launch(self):
        write(self.settings, b'{"volume": 1}')
        self.running.side_effect = [False, True]
        with self.assertRaises(clients.PlayerOpen):
            clients.fast(self.store, self.fast, "apply")
        self.running.side_effect = None
        self.assertEqual(read_json(self.settings), {"volume": 1})
        clients.fast(self.store, self.fast, "apply")
        write(self.settings, b'{"volume": 2}')
        with self.assertRaisesRegex(Error, "File changed"):
            changes = {}
            with self.store.edit(changes) as profile:
                changes.update(clients.fast_changes(self.store, self.fast, profile, "restore"))
                write(self.settings, b'{"custom_theme": "AquaTune.json"}')
        self.assertTrue((self.fast / "themes/AquaTune.json").exists())

    def test_rollback_rechecks_the_destination_after_sync(self):
        target = self.path / "xpui.spa"
        target.write_bytes(b"original")
        sync = os.fsync

        def edit_during_restore(fd):
            sync(fd)
            target.write_bytes(b"newer client")

        with patch.object(os, "fsync") as flush, self.assertRaisesRegex(OSError, "last step"):
            with core.replace_files({target: b"installed"}):
                flush.side_effect = edit_during_restore
                raise OSError("last step")
        self.assertEqual(target.read_bytes(), b"newer client")

    def test_rollback_preserves_later_edits(self):
        old = self.path / "old"
        added = self.path / "nested/added"
        removed = self.path / "removed"
        unchanged = self.path / "original"
        for path in (old, removed, unchanged):
            write(path, b"before")
        changes = {old: b"written", added: b"created", removed: None, unchanged: b"value"}
        with self.assertRaisesRegex(OSError, "last step failed"):
            with core.replace_files(changes):
                for target in (old, added, removed):
                    target.write_bytes(b"external")
                raise OSError("last step failed")
        for target in (old, added, removed):
            self.assertEqual(target.read_bytes(), b"external")
        self.assertEqual(unchanged.read_bytes(), b"before")

    def test_client_files_edited_during_apply_are_preserved(self):
        target = self.apps / "xpui.spa"
        with ZipFile(target, "w") as archive:
            archive.writestr("index.html", "<body>player</body>")
        pack = clients.pack

        def update_spotify(*args):
            packed = pack(*args)
            target.write_bytes(b"updated by client")
            return packed

        with (
            patch.object(clients, "pack", side_effect=update_spotify),
            self.assertRaisesRegex(Error, "File changed"),
        ):
            self.cli("apply", "spotify")
        self.assertEqual(target.read_bytes(), b"updated by client")
        self.assertFalse(clients.record(self.store, "spotify", target).exists())

        write(self.settings, b'{"volume": 50}')
        palette = themes.palette

        def update_settings(*args):
            self.settings.write_bytes(b'{"volume": 33}')
            return palette(*args)

        with (
            patch.object(themes, "palette", side_effect=update_settings),
            self.assertRaisesRegex(Error, "File changed"),
        ):
            clients.fast(self.store, self.fast, "apply")
        self.assertEqual(read_json(self.settings), {"volume": 33})
        self.assertFalse((self.fast / "themes/AquaTune.json").exists())

    def test_spotify_starts_during_preparation(self):
        for target in (self.apps / "xpui.spa", self.apps / "xpui/index.html"):
            if target.suffix == ".spa":
                with ZipFile(target, "w") as archive:
                    archive.writestr("index.html", "<body>player</body>")
                prepare = "pack"
            else:
                write(target, b"<body>player</body>")
                prepare = "assets"
            original = target.read_bytes()
            record = clients.record(self.store, "spotify", target)
            build = getattr(clients, prepare)

            def start_player(*args):
                result = build(*args)
                self.running.return_value = True
                return result

            with patch.object(clients, prepare, side_effect=start_player):
                self.running.return_value = False
                self.assertIn("Spotify is open", self.cli("setup"))
                self.assertFalse(record.exists())
                self.running.return_value = False
                with self.assertRaisesRegex(Error, "Quit Spotify"):
                    self.cli("apply", "spotify")
            self.assertEqual(target.read_bytes(), original)
            self.assertFalse(record.exists())
            self.assertEqual(list(target.parent.iterdir()), [target])
            self.running.return_value = False
            self.cli("apply", "spotify")
            snapshot = {p: p.read_bytes() for p in [record, *target.parent.iterdir()]}
            self.running.side_effect = [False, True]
            with self.assertRaisesRegex(Error, "Quit Spotify"):
                self.cli("restore", "spotify")
            self.assertEqual({p: p.read_bytes() for p in snapshot}, snapshot)
            self.running.side_effect = None
            self.cli("restore", "spotify")
            self.assertEqual(target.read_bytes(), original)
            target.unlink()

    @unittest.skipUnless(sys.platform == "linux", "Linux file permissions")
    def test_relative_spotify_paths_check_ancestors_above_the_working_directory(self):
        share = self.path / ".local/share"
        apps = share / "spotify/Apps"
        apps.mkdir(parents=True)
        for directory in (share.parent, share, apps.parent, apps):
            directory.chmod(0o755)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(share)
        (share / "sibling").mkdir()
        (share / "redirect").symlink_to(apps.parent)
        for target in (apps / "xpui.spa", apps / "xpui/index.html"):
            if target.suffix == ".spa":
                with ZipFile(target, "w") as archive:
                    archive.writestr("index.html", "<body>Archive</body>")
            else:
                write(target, b"<body>Unpacked</body>")
                target.parent.chmod(0o755)
            original = target.read_bytes()
            for source in ("redirect", "sibling/../redirect", "redirect/../spotify"):
                with self.subTest(source=source), self.assertRaisesRegex(Error, "private"):
                    clients.setup(self.store, source)
            for source in ("spotify", "spotify/Apps", apps.parent, "sibling/../spotify"):
                with self.subTest(source=source, target=target):
                    self.assertIn("ready", clients.setup(self.store, source))
                    clients.spotify(self.store, apps, "restore")
                    self.assertEqual(target.read_bytes(), original)
            os.chdir(share / "sibling")
            for source in ("../spotify", "../spotify/Apps"):
                with self.subTest(source=source, target=target):
                    self.cli("--spotify-path", source, "backup", "spotify")
                    self.assertIn("ready", self.cli("--spotify-path", source, "setup"))
                    self.cli("--spotify-path", source, "restore", "spotify")
                    self.assertEqual(target.read_bytes(), original)
            os.chdir(share)
            target.unlink()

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
            self.assertEqual(z.read("other"), b"untouched")
            self.assertIsNone(z.testzip())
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
        clients.spotify(self.store, self.apps, "backup", refresh=True)
        clients.spotify(self.store, self.apps, "apply")
        clients.spotify(self.store, self.apps, "restore")
        self.assertEqual(list(root.iterdir()), [index])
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

    def test_refresh_rejects_modified_assets(self):
        root = self.apps / "xpui"
        index = root / "index.html"
        write(index, b"<body>original</body>")
        clients.spotify(self.store, self.apps, "apply")
        write(index, b"<body>updated</body>")
        write(root / "aquatune.js", b"manual change")
        with self.assertRaisesRegex(Error, "outside AquaTune"):
            clients.spotify(self.store, self.apps, "backup", refresh=True)
        self.assertEqual((root / "aquatune.js").read_bytes(), b"manual change")

    def test_foreign_runtime_is_preserved(self):
        html = b'<body><script src="helper/spicetifyWrapper.js"></script></body>'
        archive = self.apps / "xpui.spa"
        with ZipFile(archive, "w") as z:
            z.writestr("index.html", html)
        for target in (archive, self.apps / "xpui/index.html"):
            if target != archive:
                write(target, html)
            original = target.read_bytes()
            with self.subTest(target=target), self.assertRaisesRegex(Error, "customization"):
                clients.setup(self.store, self.apps)
            self.assertEqual(target.read_bytes(), original)
            self.assertFalse((self.store.root / "backups").exists())

    @unittest.skipUnless(sys.platform == "linux", "Linux file permissions")
    def test_private_spotify_only_and_no_flatpak_fallback(self):
        personal = self.path / ".local/share/spotify"
        index = personal / "Apps/xpui/index.html"
        original = b"<body>personal</body>"
        write(index, original)
        flatpak = self.path / ".var/app/rocks.spotifast.Spotifast/config/spotifast"
        write(flatpak / "settings.json", b"{}")
        with (
            patch.object(Path, "home", return_value=self.path),
            patch.dict(os.environ, XDG_CONFIG_HOME=str(self.path / ".config")),
        ):
            self.assertEqual(clients.fast_config(), self.path / ".config/spotifast")
            self.assertEqual(clients.spotify_root(), personal)
            personal.chmod(0o777)
            with self.assertRaisesRegex(Error, "private"):
                clients.setup(self.store)
            self.assertEqual(index.read_bytes(), original)
            personal.chmod(0o700)
            self.assertIn("ready", clients.setup(self.store))
            clients.spotify(self.store, personal, "restore")
            self.assertEqual(index.read_bytes(), original)
            index.unlink()
            self.assertIn("not found", clients.setup(self.store))

    def test_client_and_record_roll_back_together(self):
        write(self.settings, b'{"volume": 35}')
        index = self.apps / "xpui/index.html"
        write(index, b"<body>original</body>")
        for adapter, folder, target in (
            (clients.fast, self.fast, self.settings),
            (clients.spotify, self.apps, index),
        ):
            with self.subTest(client=adapter.__name__):
                state = Path(adapter(self.store, folder, "backup"))
                original = target.read_bytes()
                snapshot = state.read_bytes()
                put = core.put_or_delete

                def fail_record(path, data, mode):
                    if path == state:
                        raise OSError("record unavailable")
                    put(path, data, mode)

                with (
                    patch.object(core, "put_or_delete", side_effect=fail_record),
                    self.assertRaises(OSError),
                ):
                    adapter(self.store, folder, "apply")
                self.assertEqual(target.read_bytes(), original)
                self.assertEqual(state.read_bytes(), snapshot)
                self.assertFalse((self.fast / "themes/AquaTune.json").exists())
                self.assertEqual(list(index.parent.iterdir()), [index])
                adapter(self.store, folder, "apply")
                applied = target.read_bytes()
                self.assertNotEqual(applied, original)
                with (
                    patch.object(core, "put_or_delete", side_effect=fail_record),
                    self.assertRaises(OSError),
                ):
                    adapter(self.store, folder, "restore")
                self.assertEqual(target.read_bytes(), applied)
                adapter(self.store, folder, "restore")
                self.assertFalse(state.exists())

    def test_theme_install_rollback_and_confirmed_restart(self):
        theme = self.path / "Ocean"
        write(theme / "color.ini", b"[2025]\nmain=abc\n[2024]\nmain=def")
        meta = market.stage(self.store, market.install_source(str(theme)))
        action = {"op": "install", "ticket": meta["ticket"]}
        before = self.store.read()
        with self.assertRaises(Error):
            native.page(self.store, self.args, action)
        self.assertEqual(self.store.read(), before)
        write(self.settings, b"{}")
        self.running.return_value = True
        with self.assertRaises(clients.PlayerOpen):
            native.page(self.store, self.args, {"op": "theme", "id": "paper"})
        result = native.page(self.store, self.args, action)
        self.assertTrue(result["restart"])
        self.assertEqual(self.store.read(), before)
        self.assertEqual(read_json(self.settings), {})
        self.running.return_value = False
        binary = str(self.path / clients.fast_name())
        argv = [
            "aquatune",
            "_restart",
            "123",
            binary,
            str(self.store.root),
            str(self.fast),
            result["deferred"],
        ]
        with (
            patch.object(sys, "argv", argv),
            patch.object(clients, "process_image", return_value=None),
            patch("time.sleep"),
            patch("os.execl", side_effect=SystemExit(0)) as launch,
            patch("subprocess.Popen") as launch_win,
        ):
            if sys.platform == "win32":
                self.assertEqual(main(), 0)
                launch_win.assert_called_once()
            else:
                with self.assertRaises(SystemExit):
                    main()
                launch.assert_called_once_with(binary, binary)
        palette = self.fast / "themes/AquaTune.json"
        self.assertEqual(read_json(self.settings)["custom_theme"], "AquaTune.json")
        self.assertEqual(read_json(palette)["colors"]["window"], "#aabbcc")
        self.assertEqual(self.store.read()["theme"], "ocean")
        self.assertFalse(self.store.read()["downloads"])
        actions = native.installed(self.store, runtime={})["rows"][0]["actions"]
        native.page(self.store, self.args, next(a for a in actions if a["label"] == "2024"))
        self.assertEqual(read_json(palette)["colors"]["window"], "#ddeeff")
        confirm = native.page(self.store, self.args, next(a for a in actions if a["op"] == "confirm"))
        native.page(self.store, self.args, confirm["rows"][0]["actions"][0])
        self.assertEqual(self.store.read()["theme"], "lagoon")
        self.assertEqual(read_json(palette)["colors"]["window"], "#0a1819")

    def test_native_approval_is_bound_to_displayed_package(self):
        self.local().save(self.store)
        actions = native.installed(self.store, runtime={})["rows"][0]["actions"]
        approve = next(a for a in actions if a["op"] == "enable")
        self.script.write_bytes(b"Spicetify.Player.next()")
        self.local().save(self.store, replace=True)
        with self.assertRaisesRegex(Error, "changed"):
            native.page(self.store, self.args, approve)
        self.assertFalse(self.store.read()["items"]["test"]["enabled"])

    def test_profile_write_failure_preserves_download(self):
        write(self.settings, b"{}")
        theme = self.path / "Ocean"
        write(theme / "color.ini", b"[A]\nmain=abc")
        meta = market.stage(self.store, market.install_source(str(theme)))
        before = self.store.read()

        def fail_profile(path, data, mode=0o600):
            if path == self.store.path:
                raise OSError("profile unavailable")
            write(path, data, mode)

        with patch.object(core, "write", side_effect=fail_profile), self.assertRaises(OSError):
            native.page(self.store, self.args, {"op": "install", "ticket": meta["ticket"]})
        self.assertEqual(self.store.read(), before)
        self.assertEqual(read_json(self.settings), {})
        self.assertFalse((self.fast / "themes/AquaTune.json").exists())
        self.assertFalse(clients.record(self.store, "spotifast", self.fast).exists())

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

    def test_native_extension_sees_profile_changes(self):
        profile = self.store.read()
        profile["items"]["clock"] = {"name": "Clock", "kind": "extension", "enabled": True}
        profile["items"]["sky"] = {"name": "Sky Blue", "kind": "theme", "schemes": ["Day", "Night"]}
        profile.update(theme="sky", scheme="Day")
        try:
            ext = engine.Extension(
                self.store,
                "clock",
                """
                const settings = Spicetify.Config;
                globalThis.readSettings = () => [settings.current_theme,settings.color_scheme,...settings.extensions].join("/");
            """,
                {},
                source="test",
                config=runtime.config(profile),
            )
        except ImportError:
            self.skipTest("quickjs-ng optional")
        self.assertEqual(ext.ctx.eval("readSettings()"), "Sky Blue/Day/Clock")
        profile["scheme"] = "Night"
        profile["items"]["more"] = {"name": "Another", "kind": "extension", "enabled": True}
        ext.configure(runtime.config(profile))
        self.assertEqual(ext.ctx.eval("readSettings()"), "Sky Blue/Night/Clock/Another")

    def test_engine_control(self):
        state = {"title": "Song", "playing": True, "duration": 120000, "position": 30000}
        try:
            runtime = engine.Extension(
                self.store,
                "test",
                'new Spicetify.Playbar.Button("Half", "play", () => Spicetify.Player.seek(0.5))',
                state,
                source="fixture",
            )
        except ImportError:
            self.skipTest("quickjs-ng optional")
        first = runtime.step(state)
        self.assertEqual(first["labels"], ["Half"])
        self.assertEqual(
            runtime.step(state, first["controls"][0])["commands"], [{"action": "seek-to", "value": 60}]
        )


if __name__ == "__main__":
    unittest.main()

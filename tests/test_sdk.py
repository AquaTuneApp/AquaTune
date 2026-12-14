# SPDX-License-Identifier: GPL-3.0-only
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from aquatune import develop, engine, market
from aquatune.__main__ import execute, parser
from aquatune.core import Error, Store

TRACK = {"title": "Demo", "playing": True, "position": 35000, "duration": 180000}


class PluginDevelopment(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / "profile")
        self.project = self.root / "rewind-ten"

    def create(self, api=None):
        with redirect_stdout(io.StringIO()):
            develop.create("extension", self.project, api)
        return market.install_source(str(self.project))

    def load(self, script, state=None):
        try:
            return engine.Extension(
                self.store, "rewind-ten", script, state or {}, source=str(self.project)
            )
        except ImportError:
            self.skipTest("quickjs-ng not installed")

    def test_generated_plugin_both_player_states(self):
        pkg = self.create()
        self.assertEqual(pkg.meta["aquatune"], {"api": 1})
        self.assertTrue((self.project / "aquatune.d.ts").exists())
        self.assertNotIn("web", pkg.meta)
        script = pkg.files["main"].decode()
        runtime = self.load(script)
        idle = runtime.step({})
        self.assertEqual(idle["labels"], ["Select a track"])
        self.assertEqual(runtime.step({}, idle["controls"][0])["commands"], [])
        playing = runtime.step(TRACK)
        self.assertEqual(playing["labels"], ["−10 s"])
        self.assertEqual(
            runtime.step(TRACK, playing["controls"][0])["commands"], [{"action": "seek-to", "value": 25}]
        )
        early = {**TRACK, "position": 3000}
        self.assertEqual(
            runtime.step(early, playing["controls"][0])["commands"], [{"action": "seek-to", "value": 0}]
        )
        self.assertEqual(runtime.step({})["labels"], ["Select a track"])

    def test_async_player_action_sees_the_new_track(self):
        plugin = self.load(
            """
            new Spicetify.Playbar.Button("Later", "clock", async () => {
                await Promise.resolve();
                Spicetify.Player.skipBack(10000);
            });
            """,
            TRACK,
        )
        button = plugin.step(TRACK)["controls"][0]
        self.assertEqual(plugin.step(TRACK, button)["commands"], [])
        following = {**TRACK, "title": "Next song", "position": 3000}
        self.assertEqual(plugin.step(following)["commands"], [{"action": "seek-to", "value": 0}])

    def test_deferred_action_waits_for_a_track_change_requested_by_an_event(self):
        plugin = self.load(
            """
            const player = Spicetify.Player;
            player.addEventListener("onprogress", () => {
                if (player.getProgress() === 36000) player.next();
            });
            new Spicetify.Playbar.Button("Later", "clock", async () => {
                await Promise.resolve();
                player.skipBack(10000);
            });
            """,
            TRACK,
        )
        button = plugin.step(TRACK)["controls"][0]
        plugin.step(TRACK, button)
        self.assertEqual(plugin.step({**TRACK, "position": 36000})["commands"], [{"action": "next"}])
        following = {**TRACK, "title": "New track", "position": 3000}
        self.assertEqual(plugin.step(following)["commands"], [{"action": "seek-to", "value": 0}])

    def test_timers_wait_for_playback_after_a_player_command(self):
        plugin = self.load(
            """
            Date.now = () => 100;
            const player = Spicetify.Player;
            setTimeout(() => player.next(), 50);
            setTimeout(() => player.skipBack(10000), 50);
            Date.now = () => 200;
            """,
            TRACK,
        )
        self.assertEqual(plugin.step(TRACK)["commands"], [{"action": "next"}])
        following = {**TRACK, "title": "New track", "position": 3000}
        self.assertEqual(plugin.step(following)["commands"], [{"action": "seek-to", "value": 0}])

    def test_starter_uses_only_documented_api(self):
        try:
            import quickjs
        except ImportError:
            self.skipTest("quickjs-ng not installed")
        script = self.create().files["main"].decode()
        js = quickjs.Context()
        js.eval("""
        const state = {track:{title:"Demo"},positionMs:35000};
        let action, position;
        const AquaTune = {register(plugin) {
          plugin.setup({
            player:{snapshot:()=>state,seek:ms=>position=ms},
            ui:{button(spec){action=spec;return spec;}},
            on(){}, notify(){}
          });
        }};
        """)
        js.eval(script)
        self.assertEqual(js.eval("action.onClick(state); position"), 25000)

    def test_spicetify_template_stays_portable(self):
        pkg = self.create("spicetify")
        self.assertNotIn("aquatune", pkg.meta)
        runtime = self.load(pkg.files["main"].decode(), TRACK)
        first = runtime.step(TRACK)
        self.assertEqual(first["labels"], ["Track time"])
        self.assertIn("Demo · 00:35", runtime.step(TRACK, first["controls"][0])["note"])

    def test_offline_tutorial_matches_generated_file(self):
        self.create()
        with redirect_stdout(io.StringIO()) as stdout:
            develop.tutorial()
        script = (self.project / "rewind-ten.js").read_text()
        self.assertIn("```js\n" + script + "```", stdout.getvalue())

    def test_simulation_reports_handler_errors(self):
        self.load("")
        self.create()
        (self.project / "rewind-ten.js").write_text("""
        AquaTune.register({id:"error", setup({ui}) {
            ui.button({label:"Broken", onClick(){ throw Error("click failed"); }});
        }});
        """)
        with self.assertRaisesRegex(Error, "click failed"):
            develop.test_plugin(self.project, 1)

    def test_import_after_regexp_is_still_a_browser_dependency(self):
        notes, web = market.scan("const apostrophe = /'/g; import('https://example.org/module.js')")
        self.assertTrue(web)
        self.assertIn("Loads external code", notes[0])
        for prefix in ("const f = s => ", "function f(){return ", "const f =\n"):
            with self.subTest(prefix=prefix):
                self.assertTrue(market.scan(prefix + "/'/.test(s); import('extra')")[1])
        self.assertEqual(market.scan("const sample = /import[(]/g; // import('example')"), ([], False))

    def test_reject_invalid_manifest_branches_before_packing(self):
        self.create()
        path = self.project / "manifest.json"
        data = json.loads(path.read_text())
        path.write_text(json.dumps({**data, "branch": "café"}))
        with redirect_stdout(io.StringIO()):
            develop.check(self.project)
        for branch in (
            "",
            "release candidate",
            "release//preview",
            "release/",
            "feature..preview",
            42,
            None,
        ):
            path.write_text(json.dumps({**data, "branch": branch}))
            with self.subTest(branch=branch), self.assertRaisesRegex(Error, "Invalid GitHub ref"):
                develop.check(self.project, True)
            self.assertFalse((self.project.parent / "rewind-ten.zip").exists())

    def test_simulation_ignores_browser_apis_in_comments_and_strings(self):
        self.create()
        with (self.project / "rewind-ten.js").open("a") as script:
            script.write(r"""
                // import() is unavailable here
                /* Spicetify.React
                   Spicetify.CosmosAsync */
                const message = "Don't call Spicetify.ReactDOM";
                const example = 'An escaped quote \' followed by import("missing")';
                const hint = `Spicetify.React and ${"import()"}`;
            """)
        self.assertEqual(market.install_source(str(self.project)).meta["notes"], [])
        self.load("")
        with redirect_stdout(io.StringIO()) as stdout:
            develop.test_plugin(self.project, 1)
        self.assertEqual(json.loads(stdout.getvalue())["commands"], [{"action": "seek-to", "value": 25}])

    def test_simulation_rejects_executable_browser_dependencies(self):
        self.create()
        for code in (
            'import("./module.js")',
            "Spicetify.React.createElement('div')",
            "Spicetify.ReactDOM.render()",
            "Spicetify.CosmosAsync.get()",
            "`value: ${Spicetify.React.version}`",
        ):
            with self.subTest(code=code):
                (self.project / "rewind-ten.js").write_text(code)
                with self.assertRaisesRegex(Error, "standalone"):
                    develop.test_plugin(self.project)

    def test_unsupported_sdk_version(self):
        self.create()
        path = self.project / "manifest.json"
        manifest = json.loads(path.read_text())
        for value in (None, [], {"api": True}, {"api": 2}, {"api": "1"}):
            with self.subTest(value=value):
                path.write_text(json.dumps(dict(manifest, aquatune=value)))
                with self.assertRaisesRegex(Error, "Unsupported AquaTune API"):
                    develop.check(self.project)
                with self.assertRaisesRegex(Error, "Unsupported AquaTune API"):
                    market.install_source(str(self.project))

    def test_simulation_has_no_live_profile(self):
        self.create()
        self.load("")
        self.store.root.mkdir()
        with (self.project / "rewind-ten.js").open("a") as script:
            script.write('AquaTune.register({id:"save",setup({settings}){settings.set("used",true)}});')
        sentinel = b'{"theme":"paper","scheme":null,"items":{}}'
        self.store.path.write_bytes(sentinel)
        with (
            patch.dict(os.environ, AQUATUNE_HOME=str(self.store.root)),
            redirect_stdout(io.StringIO()) as stdout,
        ):
            args = parser().parse_args(["test", str(self.project), "--press", "1"])
            self.assertEqual(Path(args.home), self.store.root)
            execute(args)
        result = json.loads(stdout.getvalue())
        self.assertEqual(result["commands"], [{"action": "seek-to", "value": 25}])
        self.assertEqual(result["note"], "Demo · 25 s")
        self.assertEqual(self.store.path.read_bytes(), sentinel)
        self.assertEqual(list(self.store.root.iterdir()), [self.store.path])
        with self.assertRaisesRegex(Error, "Button 2 unavailable"):
            develop.test_plugin(self.project, 2)
        with self.assertRaisesRegex(Error, "Button 0 unavailable"):
            develop.test_plugin(self.project, 0)

    def test_simulation_starts_with_demo(self):
        self.load("")
        self.create()
        (self.project / "rewind-ten.js").write_text("""
        AquaTune.register({id:"demo", setup({player,on,ui,settings}) {
          const state = player.snapshot();
          if (state.track?.title === "Demo" && state.positionMs === 35000 && state.playing) {
            ui.button({label:"Pause", onClick:player.pause});
          }
          on("track", () => player.next());
          settings.set("test", true);
        }});
        """)
        with redirect_stdout(io.StringIO()) as stdout:
            develop.test_plugin(self.project, 1)
        self.assertEqual(json.loads(stdout.getvalue())["commands"], [{"action": "pause"}])

    def test_events_capabilities_and_disposal(self):
        runtime = self.load("""
        if (AquaTune.client !== "spotifast" || AquaTune.mode !== "native" ||
            AquaTune.supports("ui.page") || AquaTune.supports("dom") ||
            !AquaTune.supports("ui.button")) throw Error("Wrong features");
        globalThis.calls = [];
        globalThis.stop = AquaTune.register({id:"tester", setup({player,on,ui,settings}) {
          const off = on("progress", () => calls.push("stale"));
          off(); off();
          on("track", s => calls.push(s.track?.title));
          on("playback", s => calls.push(s.playing));
          on("progress", s => calls.push(s.positionMs));
          on("volume", s => calls.push(s.volume));
          ui.button({label:"End",onClick:() => player.seek(999999)});
          settings.set("step", {seconds:10});
          return () => calls.push("disposed");
        }});
        AquaTune.register({id:"other",setup({settings}){
          if (settings.get("step", false)) throw Error("Storage collision");
        }});
        """)
        state = {**TRACK, "volume": 0.5}
        first = runtime.step(state)
        self.assertEqual(first["labels"], ["End"])
        self.assertEqual(
            runtime.step(state, first["controls"][0])["commands"], [{"action": "seek-to", "value": 180}]
        )
        runtime.ctx.eval("stop(); stop();")
        self.assertEqual(runtime.step({})["labels"], [])
        self.assertEqual(
            json.loads(runtime.ctx.eval("JSON.stringify(calls)")), ["Demo", True, 35000, 0.5, "disposed"]
        )
        other = self.load("""
        AquaTune.register({id:"tester", setup({settings}) {
          globalThis.saved = settings.get("step").seconds;
          settings.remove("step");
        }});
        """)
        self.assertEqual(other.ctx.eval("saved"), 10)

    def test_failed_setup_and_duplicate_leave_no_orphan_controls(self):
        runtime = self.load("""
        try {
          AquaTune.register({id:"x",setup({ui, on}){
            ui.button({label:"Broken", onClick(){}});
            on("track", () => Spicetify.Player.next());
            throw Error("setup failed");
          }});
        } catch(e) { if (e.message !== "setup failed") throw e; }
        AquaTune.register({id:"x",setup({ui}){ui.button({label:"Good",onClick(){}});}});
        try {
          AquaTune.register({id:"x", setup(){}});
          throw Error("duplicate registered");
        } catch(e) { if (!e.message.includes("Already registered")) throw e; }
        """)
        result = runtime.step(TRACK)
        self.assertEqual(result["labels"], ["Good"])
        self.assertEqual(result["commands"], [])

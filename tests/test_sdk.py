# SPDX-License-Identifier: GPL-3.0-only
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from aquatune import develop, engine, market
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
            return engine.Extension(self.store, "rewind-ten", script, state or {})
        except ImportError:
            self.skipTest("quickjs-ng not installed")

    def test_generated_plugin_both_player_states(self):
        pkg = self.create()
        self.assertEqual(pkg.meta["aquatune"], {"api": 1})
        self.assertTrue((self.project / "aquatune.d.ts").exists())
        self.assertNotIn("web", pkg.meta)
        script = pkg.files["main"].decode()
        self.assertNotIn("Spicetify", script)
        runtime = self.load(script)
        self.assertEqual(runtime.step({})["labels"], ["Select a track"])
        self.assertEqual(runtime.step({}, 0)["commands"], [])
        self.assertEqual(runtime.step(TRACK)["labels"], ["−10 s"])
        self.assertEqual(runtime.step(TRACK, 0)["commands"], [{"action": "seek-to", "value": 25}])
        early = {**TRACK, "position": 3000}
        self.assertEqual(runtime.step(early, 0)["commands"], [{"action": "seek-to", "value": 0}])
        self.assertEqual(runtime.step({})["labels"], ["Select a track"])

    def test_spicetify_template_stays_portable(self):
        pkg = self.create("spicetify")
        self.assertNotIn("aquatune", pkg.meta)
        runtime = self.load(pkg.files["main"].decode(), TRACK)
        self.assertEqual(runtime.step(TRACK)["labels"], ["Track time"])
        self.assertIn("Demo · 00:35", runtime.step(TRACK, 0)["note"])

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
        pkg = self.create()
        self.load(pkg.files["main"].decode())
        with redirect_stdout(io.StringIO()) as stdout:
            develop.test_plugin(self.project, 1)
        result = json.loads(stdout.getvalue())
        self.assertEqual(result["commands"], [{"action": "seek-to", "value": 25}])
        self.assertEqual(result["note"], "Demo · 25 s")
        self.assertFalse(self.store.root.exists())
        with self.assertRaisesRegex(Error, "Button 2 unavailable"):
            develop.test_plugin(self.project, 2)
        with self.assertRaisesRegex(Error, "Button 0 unavailable"):
            develop.test_plugin(self.project, 0)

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
        self.assertEqual(runtime.step(state)["labels"], ["End"])
        self.assertEqual(runtime.step(state, 0)["commands"], [{"action": "seek-to", "value": 180}])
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

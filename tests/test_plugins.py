# SPDX-License-Identifier: GPL-3.0-only
import json
import tempfile
import time
import unittest
from pathlib import Path

from aquatune import engine, market
from aquatune.core import Store

ROOT = Path(__file__).resolve().parents[1]
NAMES = [
    "Loop Section",
    "Never Again",
    "Sleep Timer",
    "Moments",
    "Quick Seek",
    "Volume Steps",
    "Player Modes",
    "Listening Stats",
    "Resume Long Tracks",
    "Fresh Only",
    "Aqua Lyrics",
    "Quiet Ads",
]
SONG = {
    "title": "Song",
    "artist": "Band",
    "uri": "spotify:track:one",
    "playing": True,
    "position": 35000,
    "duration": 180000,
    "volume": 0.5,
    "shuffle": False,
    "repeat": "off",
    "saved": False,
}
OTHER = {**SONG, "title": "Other", "artist": "Someone", "uri": "spotify:track:two", "position": 0}
NEXT = [{"action": "next"}]
PAUSE = [{"action": "pause"}]


def seek(value):
    return [{"action": "seek-to", "value": value}]


class Plugins(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))

    def load(self, name, state=SONG):
        script = market.install_source(str(ROOT), name).files["main"].decode()
        try:
            self.plugin = engine.Extension(self.store, name, script, state, source="test")
        except ImportError:
            self.skipTest("quickjs-ng not installed")
        # Timers start on the real clock, so the fixture clock has to run ahead of it.
        self.now = int(time.time() * 1000) + 5000
        self.wait(0)
        self.step(state)

    def wait(self, seconds):
        self.now += int(seconds * 1000)
        self.plugin.ctx.eval(f"Date.now = () => {self.now}")

    def step(self, state, control=None):
        self.last = self.plugin.step(state, control)
        self.assertNotIn("errors", self.last)
        return self.last["commands"]

    def press(self, label, state=SONG):
        self.step(state)
        index = self.last["labels"].index(label)
        return self.step(state, self.last["controls"][index])

    def test_manifest_lists_every_plugin(self):
        entries = json.loads((ROOT / "manifest.json").read_text())
        self.assertEqual([e["name"] for e in entries], NAMES)
        self.assertEqual(
            sorted(e["main"] for e in entries),
            sorted(f"plugins/{p.name}" for p in ROOT.glob("plugins/*.js")),
        )
        for name in NAMES:
            meta = market.install_source(str(ROOT), name).meta
            self.assertEqual(meta["aquatune"], {"api": 1})
            self.assertFalse(meta.get("web"))

    def test_every_button_is_safe_without_a_track(self):
        for name in NAMES:
            with self.subTest(name):
                self.load(name, {})
                for label in self.last["labels"]:
                    self.load(name, {})
                    commands = self.press(label, {})
                    self.assertFalse([c for c in commands if c["action"] != "volume"])

    def test_quiet_ads(self):
        ad = {**SONG, "title": "Buy now", "uri": "spotify:ad:one"}
        silent = {**ad, "volume": 0}
        self.load("Quiet Ads")
        self.assertEqual(self.step(ad), [{"action": "volume", "value": 0}])
        self.assertEqual(self.step(silent), [])
        self.assertEqual(self.step({**OTHER, "volume": 0}), [{"action": "volume", "value": 50}])
        self.assertEqual(self.step(OTHER), [])
        # A level picked during the ad stays.
        self.step(ad)
        self.step(silent)
        self.assertEqual(self.step({**OTHER, "volume": 0.3}), [])
        # Closing the player during an ad keeps the previous level.
        self.step(ad)
        self.load("Quiet Ads", silent)
        self.assertEqual(self.step({**OTHER, "volume": 0}), [{"action": "volume", "value": 50}])
        self.press("Quiet ads · on")
        self.assertEqual(self.step(ad), [])

    def test_loop_section(self):
        self.load("Loop Section")
        self.press("Loop · set A")
        self.press("Loop · set B", {**SONG, "position": 36000})
        self.assertIn("three seconds", self.last["note"])
        self.assertEqual(self.press("Loop · set B", {**SONG, "position": 50400}), seek(35))
        self.assertIn("Stop loop · 0:35–0:50", self.last["labels"])
        self.assertEqual(self.step({**SONG, "position": 50500}), [])
        self.wait(2)
        self.assertEqual(self.step({**SONG, "position": 40000}), [])
        self.assertEqual(self.step({**SONG, "position": 50100}), seek(35))
        self.assertEqual(self.step({**SONG, "position": 50200}), [])
        self.wait(2)
        self.assertEqual(self.step({**SONG, "position": 51000, "playing": False}), [])
        self.step({**SONG, "position": 40000, "uri": ""})
        self.assertIn("Stop loop · 0:35–0:50", self.last["labels"])
        self.assertEqual(self.step({**OTHER, "position": 60000}), [])
        self.assertEqual(self.last["labels"], ["Loop · set A"])

    def test_loop_ends_before_the_track_does(self):
        self.load("Loop Section")
        self.press("Loop · set A")
        self.press("Loop · set B", {**SONG, "position": 180000})
        self.assertIn("Stop loop · 0:35–2:58", self.last["labels"])

    def test_never_again_blocks_track_and_remembers(self):
        self.load("Never Again")
        self.assertEqual(self.press("Never play this track"), NEXT)
        self.assertEqual(self.step({**OTHER, "artist": "Band"}), [])
        self.load("Never Again", OTHER)
        self.assertIn("Unblock Song", self.last["labels"])
        self.assertEqual(self.step({**SONG, "playing": False}), [])
        self.assertEqual(self.step(SONG), NEXT)
        self.step(OTHER)
        self.press("Unblock Song", OTHER)
        self.wait(5)
        self.assertEqual(self.step(SONG), [])

    def test_never_again_skips_once_and_matches_whole_artists(self):
        self.load("Never Again")
        self.press("Never play this artist")
        self.step({**OTHER, "playing": False})
        self.wait(5)
        guest = {**OTHER, "title": "Duet", "artist": "Singer, Band"}
        self.assertEqual(self.step(guest), NEXT)
        self.assertEqual(self.step({**guest, "playing": False}), [])
        self.assertEqual(self.step(guest), [])
        self.assertEqual(self.step({**OTHER, "title": "Fine", "artist": "Bandits"}), [])

    def test_never_again_stops_endless_skipping(self):
        self.load("Never Again")
        self.press("Never play this artist")
        actions = [self.step({**SONG, "title": f"T{i}", "uri": f"u{i}"}) for i in range(11)]
        self.assertEqual(actions, [NEXT] * 10 + [PAUSE])

    def test_sleep_timer_minutes(self):
        self.load("Sleep Timer")
        self.press("Sleep in 15 min")
        self.assertIn("Cancel · 15 min left", self.last["labels"])
        self.wait(14 * 60)
        self.assertEqual(self.step(OTHER), [])
        self.assertIn("Cancel · 1 min left", self.last["labels"])
        self.wait(61)
        self.assertEqual(self.step(OTHER), PAUSE)
        self.wait(61)
        self.assertEqual(self.step(OTHER), [])
        self.assertIn("Sleep timer off", self.last["labels"])

    def test_sleep_timer_cancel_and_already_paused(self):
        self.load("Sleep Timer")
        self.press("Sleep in 15 min")
        self.press("Cancel · 15 min left")
        self.wait(16 * 60)
        self.assertEqual(self.step(SONG), [])
        self.press("Sleep in 15 min")
        self.wait(16 * 60)
        self.assertEqual(self.step({**SONG, "playing": False}), [])

    def test_sleep_after_track(self):
        self.load("Sleep Timer")
        self.press("Sleep after this track")
        self.assertEqual(self.step({**SONG, "position": 1000}), [])
        self.assertEqual(self.step({**SONG, "uri": ""}), [])
        self.assertEqual(self.step(OTHER), PAUSE)
        self.press("Sleep after this track")
        self.assertEqual(self.step({**SONG, "position": 178000}), [])
        self.assertEqual(self.step({**SONG, "position": 500}), PAUSE)

    def test_moments(self):
        self.load("Moments")
        self.assertEqual(self.last["labels"], ["Save this moment"])
        self.press("Save this moment", {**SONG, "position": 90700})
        self.press("Save this moment")
        saved = ["Save this moment", "Go to 0:35", "Go to 1:30", "Forget moments in this track"]
        self.assertEqual(self.last["labels"], saved)
        self.press("Save this moment")
        self.assertEqual(self.last["labels"], saved)
        self.step(OTHER)
        self.assertEqual(self.last["labels"], ["Save this moment"])
        self.load("Moments")
        self.assertEqual(self.press("Go to 1:30"), seek(90))
        self.press("Forget moments in this track")
        self.assertEqual(self.last["labels"], ["Save this moment"])

    def test_quick_seek(self):
        self.load("Quick Seek")
        self.assertEqual(self.press("−30 s"), seek(5))
        self.assertEqual(self.press("+10 s"), seek(45))
        self.assertEqual(self.press("−30 s", {**SONG, "position": 3000}), seek(0))
        self.assertEqual(self.press("+30 s", {**SONG, "position": 170000}), seek(179))
        self.assertEqual(self.press("Restart track"), seek(0))

    def test_volume_steps(self):
        def volume(value):
            return [{"action": "volume", "value": value}]

        self.load("Volume Steps")
        self.assertEqual(self.press("Volume −1%"), volume(49))
        self.assertEqual(self.press("Volume +5%", {**SONG, "volume": 0.98}), volume(100))
        self.assertEqual(self.press("Volume −5%", {**SONG, "volume": 0.02}), volume(0))
        self.assertEqual(self.press("Set volume to 30%"), volume(30))
        self.press("Remember 42%", {**SONG, "volume": 0.42})
        self.load("Volume Steps")
        self.assertEqual(self.press("Set volume to 42%"), volume(42))

    def test_player_modes(self):
        self.load("Player Modes")
        self.assertEqual(self.last["labels"], ["Shuffle · off", "Repeat · off", "Like"])
        self.assertEqual(self.press("Shuffle · off"), [{"action": "shuffle", "value": "on"}])
        self.assertEqual(self.press("Repeat · off"), [{"action": "repeat", "value": "context"}])
        self.assertEqual(self.press("Like"), [{"action": "like"}])
        state = {**SONG, "position": 36000, "saved": True, "repeat": "track", "shuffle": True}
        self.step(state)
        self.assertEqual(self.press("Repeat · one", state), [{"action": "repeat", "value": "off"}])
        self.assertEqual(self.press("Remove like", state), [{"action": "like"}])

    def test_player_modes_without_support(self):
        plain = {k: v for k, v in SONG.items() if k not in ("shuffle", "repeat", "saved")}
        self.load("Player Modes", plain)
        for label in ("Shuffle", "Repeat", "Like"):
            self.assertEqual(self.press(label, plain), [])
            self.assertIn("does not support", self.last["note"])

    def play(self, state, start, end):
        commands = []
        for position in range(start, end + 1, 5000):
            self.wait(5)
            commands += self.step({**state, "position": position})
        return commands

    def test_listening_stats(self):
        self.load("Listening Stats", {**SONG, "position": 0})
        self.play(SONG, 0, 65000)
        self.assertIn("Today · 1 min", self.last["labels"])
        self.step({**SONG, "position": 170000})
        self.assertIn("Today · 1 min", self.last["labels"])
        self.step(OTHER)
        self.play(OTHER, 0, 20000)
        self.press("Top artists", {**OTHER, "position": 20000})
        self.assertIn("1. Band (1)", self.last["note"])
        self.assertNotIn("Someone", self.last["note"])
        self.play(SONG, 0, 30000)
        self.press("Top tracks", {**SONG, "position": 30000})
        self.assertIn("1. Song (2)", self.last["note"])
        self.load("Listening Stats", OTHER)
        self.press("Clear statistics", OTHER)
        self.press("Top tracks", OTHER)
        self.assertIn("1. Song (2)", self.last["note"])
        self.press("Clear statistics", OTHER)
        self.press("Top tracks", OTHER)
        self.assertIn("Play a track", self.last["note"])

    def test_resume_long(self):
        show = {**SONG, "title": "Podcast", "duration": 3600000}
        self.load("Resume Long Tracks", {**show, "position": 0})
        self.step({**show, "position": 1200000})
        self.step(OTHER)
        self.assertEqual(self.step({**show, "position": 0}), [])
        self.assertEqual(self.step({**show, "position": 1000}), seek(1197))
        self.assertEqual(self.step({**show, "position": 1000}), [])
        self.assertEqual(self.step({**show, "position": 1198000}), [])
        self.assertEqual(self.press("Start from the beginning", {**show, "position": 1199000}), seek(0))
        self.step(OTHER)
        self.step({**show, "position": 0})
        self.assertEqual(self.step({**show, "position": 1000}), [])

    def test_resume_long_forgets_finished_and_short_tracks(self):
        show = {**SONG, "title": "Podcast", "duration": 3600000}
        self.load("Resume Long Tracks", {**show, "position": 0})
        self.step({**show, "position": 1200000})
        self.step({**show, "position": 3580000})
        self.step({**SONG, "position": 90000})
        for state in (show, SONG):
            self.step(OTHER)
            self.step({**state, "position": 0})
            self.assertEqual(self.step({**state, "position": 1000}), [])

    def test_fresh_only(self):
        self.load("Fresh Only", {**SONG, "position": 0})
        self.play(SONG, 0, 35000)
        self.step(OTHER)
        self.assertEqual(self.step({**SONG, "position": 0}), [])
        self.step(OTHER)
        self.press("Fresh only · off", OTHER)
        self.assertEqual(self.step({**SONG, "position": 0}), NEXT)
        self.assertEqual(self.step({**SONG, "position": 500}), [])
        self.assertEqual(self.step(OTHER), [])
        self.wait(25 * 3600)
        self.assertEqual(self.step({**SONG, "position": 0}), [])

    def test_fresh_only_gives_up_on_a_familiar_playlist(self):
        self.load("Fresh Only", OTHER)
        songs = [{**SONG, "title": f"T{i}", "position": 0} for i in range(11)]
        for song in songs:
            self.step(song)
            self.play(song, 0, 35000)
        self.step(OTHER)
        self.press("Fresh only · off", OTHER)
        self.assertEqual([self.step(song) for song in songs], [NEXT] * 10 + [[]])
        self.assertIn("Fresh only · off", self.last["labels"])

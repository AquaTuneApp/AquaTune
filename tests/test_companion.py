# SPDX-License-Identifier: GPL-3.0-only
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aquatune import companion, market
from aquatune.core import Error, Store

ROOT = Path(__file__).resolve().parents[1]


def reply(metadata=None, **props):
    kinds = {str: "s", bool: "b", int: "x", float: "d", list: "as"}

    def wrap(values):
        return {k: {"type": kinds[type(v)], "data": v} for k, v in values.items()}

    data = wrap(props)
    data["Metadata"] = {"type": "a{sv}", "data": wrap(metadata or {})}
    return json.dumps({"type": "a{sv}", "data": [data]})


META = {
    "mpris:trackid": "/com/spotify/track/abc123",
    "mpris:length": 180_000_000,
    "xesam:title": "Song",
    "xesam:artist": ["Band", "Guest"],
}
PLAYING = {
    "PlaybackStatus": "Playing",
    "Position": 35_000_000,
    "Volume": 0.5,
    "Shuffle": False,
    "LoopStatus": "None",
}


class Companion(unittest.TestCase):
    def player(self, **changes):
        self.calls = []
        self.reply = reply(META, **{**PLAYING, **changes})

        def bus(*args, deadline=None):
            if "GetAll" in args:
                return self.reply
            self.calls.append(args[4:] if args[0] == "call" else args[4:])
            return ""

        patcher = patch.object(companion, "bus", bus)
        patcher.start()
        self.addCleanup(patcher.stop)
        player = companion.Mpris("swiftify")
        player.read()
        return player

    def test_reads_player_state(self):
        state = self.player().state
        self.assertEqual(
            (state["title"], state["artist"], state["position"], state["duration"], state["volume"]),
            ("Song", "Band, Guest", 35000, 180000, 0.5),
        )
        self.assertEqual(state["uri"], "spotify:track:abc123")
        self.assertEqual((state["shuffle"], state["repeat"]), (False, "off"))
        self.assertNotIn("saved", state)

    def test_minimal_and_invalid_players(self):
        state, track = companion.parse(reply(PlaybackStatus="Stopped"))
        self.assertEqual((state["title"], state["volume"], track), ("", 1, ""))
        self.assertNotIn("shuffle", state)
        for data in ("", "{}", '{"data":[]}', '{"data":[5]}'):
            with self.assertRaises(Error):
                companion.parse(data)

    def test_commands(self):
        player = self.player()
        for action, value, expected in (
            ("next", None, ("Next",)),
            ("seek-to", 25, ("SetPosition", "ox", "/com/spotify/track/abc123", "25000000")),
            ("volume", 40, ("Volume", "d", "0.40")),
            ("volume-up", None, ("Volume", "d", "0.55")),
            ("mute", None, ("Volume", "d", "0.00")),
            ("shuffle", "on", ("Shuffle", "b", "true")),
            ("repeat", "track", ("LoopStatus", "s", "Track")),
            ("repeat", None, ("LoopStatus", "s", "Playlist")),
            ("play-uri", "spotify:track:abc", ("OpenUri", "s", "spotify:track:abc")),
        ):
            self.calls.clear()
            player.control(action, value)
            self.assertEqual(self.calls, [expected], action)
        for action, value in (("like", None), ("seek-to", -1), ("play-uri", "file:///etc/passwd")):
            with self.assertRaises(Error):
                player.control(action, value)

    def test_choose_player(self):
        self.assertEqual(companion.choose(None, ["swiftify"]), "swiftify")
        self.assertEqual(companion.choose("VLC", ["spotify", "vlc.instance7"]), "vlc.instance7")
        for name, running in ((None, []), (None, ["a", "b"]), ("spot", ["spotify"])):
            with self.assertRaises(Error):
                companion.choose(name, running)

    def test_finds_controls_after_details_change(self):
        rows = [("a", "1", "Cancel · 14 min left"), ("a", "2", "Sleep"), ("b", "3", "Sleep")]
        self.assertEqual(companion.find(rows, "a", "Cancel · 15 min left"), ("a", "1"))
        self.assertEqual(companion.find(rows, "b", "Sleep"), ("b", "3"))
        self.assertIsNone(companion.find(rows, "b", "Cancel"))
        self.assertEqual(companion.clean("a\x1b[2Jb"), "a [2Jb")

    def session(self, *names, enable=True):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        for name in names:
            market.install_source(str(ROOT), name).save(self.store, enable=enable)
        session = companion.Session(self.store, self.player())
        try:
            session.step()
        except Error as exc:
            if "quickjs" in str(exc):
                self.skipTest(str(exc))
            raise
        return session

    def use(self, session, label):
        key, control, _ = next(row for row in session.controls() if row[2] == label)
        self.calls.clear()
        return session.step((key, control))

    def test_plugins_control_the_player(self):
        session = self.session("Quick Seek", "Player Modes")
        self.use(session, "−10 s")
        self.assertEqual(self.calls, [("SetPosition", "ox", "/com/spotify/track/abc123", "25000000")])
        self.use(session, "Shuffle · off")
        self.assertEqual(self.calls, [("Shuffle", "b", "true")])
        notes = self.use(session, "Like")
        self.assertEqual(self.calls, [])
        self.assertIn("does not support", notes[0])

    def test_only_enabled_plugins_run(self):
        session = self.session("Quick Seek", enable=False)
        self.assertEqual(session.controls(), [])
        session = self.session("Quick Seek")
        self.assertTrue(session.controls())
        self.store.change("quick-seek", "disable")
        session.step()
        self.assertEqual(session.controls(), [])

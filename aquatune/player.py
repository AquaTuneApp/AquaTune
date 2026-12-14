# SPDX-License-Identifier: GPL-3.0-only
"""Spotifast control protocol. No command or path comes directly from JS."""

import re
import shutil
import subprocess
import time
from threading import Lock

from .core import Error

SIMPLE = {
    "play",
    "pause",
    "play-pause",
    "next",
    "previous",
    "like",
    "mute",
    "volume-up",
    "volume-down",
    "repeat",
    "shuffle",
}
MODES = {"repeat": ("off", "context", "track"), "shuffle": ("on", "off")}
COMMAND_TIMEOUT = 4
URI_TIMEOUT = 2


def remaining(limit, deadline):
    if deadline is None:
        return limit
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise Error("Spotifast request timed out")
    return min(seconds, limit)


def command(action, value=None):
    if isinstance(action, str):
        if action in SIMPLE and value is None:
            return [action]
        if action in MODES and value in MODES[action]:
            return [action, value]
        if action in ("seek-to", "volume") and type(value) is int:
            if 0 <= value <= (100 if action == "volume" else 604800):
                return [action, str(value)]
        if (
            action == "play-uri"
            and isinstance(value, str)
            and re.fullmatch(
                r"spotify:(?:track|episode|album|playlist|show|artist):[A-Za-z0-9]{1,64}", value
            )
        ):
            return [action, value]
    raise Error("Invalid player action or parameter")


def parse(line):
    fields = line.rstrip("\n\r").split("\t")
    if fields[0] == "stopped":
        return {"connected": True, "playing": False}
    if len(fields) < 9 or fields[0] not in ("playing", "paused"):
        raise Error("Unsupported Spotifast now-playing response")
    state, title, artist, album, pos, duration, volume, shuffle, repeat, art, saved, *_ = fields + [
        "",
        "",
    ]
    return dict(
        connected=True,
        playing=state == "playing",
        title=title,
        artist=artist,
        album=album,
        position=int(pos),
        duration=int(duration),
        volume=int(volume) / 100,
        shuffle=shuffle == "on",
        repeat=repeat,
        art=art,
        saved=saved == "yes",
    )


class Player:
    def __init__(self, binary):
        self.binary = binary
        self.lock = Lock()
        self.track = None
        self.uri = ""

    def call(self, args, deadline):
        try:
            proc = subprocess.run(
                [self.binary, *args],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=remaining(COMMAND_TIMEOUT, deadline),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise Error("Spotifast command timed out") from exc
        except OSError as exc:
            raise Error("Spotifast unavailable. Start it or specify --spotifast-bin.") from exc
        if proc.returncode:
            raise Error("Spotifast did not accept the command. Check that the player is running.")
        return proc.stdout

    def control(self, action, value=None, *, deadline=None):
        with self.lock:
            self.call(command(action, value), deadline)

    def read(self, *, deadline=None):
        with self.lock:
            try:
                state = parse(self.call(["now-playing", "--raw"], deadline))
            except (Error, ValueError) as exc:
                return {"connected": False, "error": str(exc)}
            track = tuple(state.get(k) for k in ("title", "artist", "album", "duration"))
            if track != self.track:
                self.track, self.uri = track, ""
                if state.get("title") and shutil.which("playerctl"):
                    self.uri = self.get_uri(deadline)
            state["uri"] = self.uri
            return state

    @staticmethod
    def get_uri(deadline):
        try:
            result = subprocess.run(
                ["playerctl", "--player=spotifast", "metadata", "--format", "{{xesam:url}}"],
                capture_output=True,
                text=True,
                timeout=remaining(URI_TIMEOUT, deadline),
            )
        except (Error, OSError, subprocess.TimeoutExpired):
            return ""
        match = re.search(r"(track|episode)[/:]([a-zA-Z0-9]+)", result.stdout)
        return "spotify:" + ":".join(match.groups()) if match else ""

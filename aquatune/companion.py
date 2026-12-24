# SPDX-License-Identifier: GPL-3.0-only
"""Run approved plugins with any Linux player that implements the MPRIS standard."""

import json
import re
import select
import subprocess
import sys
import time

from . import runtime
from .core import Error
from .engine import Extension, version
from .player import COMMAND_TIMEOUT, command, remaining

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
IFACE = "org.mpris.MediaPlayer2.Player"
METHODS = {
    "play": "Play",
    "pause": "Pause",
    "play-pause": "PlayPause",
    "next": "Next",
    "previous": "Previous",
}
LOOP = {"off": "None", "context": "Playlist", "track": "Track"}


def bus(*args, deadline=None):
    try:
        proc = subprocess.run(
            ["busctl", "--user", "--json=short", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=remaining(COMMAND_TIMEOUT, deadline),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise Error("The player did not answer in time") from exc
    except OSError as exc:
        raise Error("The companion needs busctl from systemd and a desktop session") from exc
    if proc.returncode:
        raise Error("The player did not accept the command")
    return proc.stdout


def players():
    names = (row.get("name", "") for row in json.loads(bus("list")))
    return sorted(name.removeprefix(PREFIX) for name in names if name.startswith(PREFIX))


def choose(name, running):
    if name is None:
        if len(running) == 1:
            return running[0]
        if not running:
            raise Error("No running player found. Start one and try again.")
        raise Error("Choose a player with --player: " + ", ".join(running))
    for candidate in running:
        # Some players add a process suffix, such as vlc.instance123.
        if candidate.lower() == name.lower() or candidate.lower().startswith(name.lower() + "."):
            return candidate
    raise Error(f"{name} is not running. Available: {', '.join(running) or 'none'}")


def parse(reply):
    """Translate MPRIS properties to the shared player state. Unsupported fields stay out."""

    def text(value):
        return value if isinstance(value, str) else ""

    def number(value):
        return value if type(value) in (int, float) else 0

    try:
        props = {k: v["data"] for k, v in json.loads(reply)["data"][0].items()}
        raw = props.get("Metadata") or {}
        meta = {k: v["data"] for k, v in raw.items()}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise Error("Unsupported player response") from exc
    status = props.get("PlaybackStatus")
    artists = meta.get("xesam:artist")
    if isinstance(artists, list):
        artists = ", ".join(item for item in artists if isinstance(item, str))
    match = re.search(
        r"(track|episode)[/:]([a-zA-Z0-9]+)",
        text(meta.get("xesam:url")) + " " + text(meta.get("mpris:trackid")),
    )
    state = {
        "connected": True,
        "playing": status == "Playing",
        "title": text(meta.get("xesam:title")) if status != "Stopped" else "",
        "artist": text(artists),
        "album": text(meta.get("xesam:album")),
        "art": text(meta.get("mpris:artUrl")),
        "uri": "spotify:" + ":".join(match.groups()) if match else "",
        "duration": max(0, int(number(meta.get("mpris:length")) // 1000)),
        "position": max(0, int(number(props.get("Position")) // 1000)),
        "volume": min(1, max(0, number(props.get("Volume", 1)))),
    }
    if type(props.get("Shuffle")) is bool:
        state["shuffle"] = props["Shuffle"]
    modes = {v: k for k, v in LOOP.items()}
    if props.get("LoopStatus") in modes:
        state["repeat"] = modes[props["LoopStatus"]]
    return state, text(meta.get("mpris:trackid"))


class Mpris:
    def __init__(self, name):
        self.service = PREFIX + name
        self.state, self.track = {}, ""
        self.muted = None

    def read(self, *, deadline=None):
        reply = bus(
            "call",
            self.service,
            PATH,
            "org.freedesktop.DBus.Properties",
            "GetAll",
            "s",
            IFACE,
            deadline=deadline,
        )
        self.state, self.track = parse(reply)
        return self.state

    def call(self, method, *args, deadline=None):
        bus("call", self.service, PATH, IFACE, method, *args, deadline=deadline)

    def set(self, name, kind, value, *, deadline=None):
        bus("set-property", self.service, PATH, IFACE, name, kind, value, deadline=deadline)

    def control(self, action, value=None, *, deadline=None):
        command(action, value)
        if action in METHODS:
            self.call(METHODS[action], deadline=deadline)
        elif action == "seek-to":
            if not re.fullmatch(r"/[A-Za-z0-9_/]*", self.track):
                raise Error("This player does not support exact seeking")
            self.call("SetPosition", "ox", self.track, str(value * 1_000_000), deadline=deadline)
        elif action == "play-uri":
            self.call("OpenUri", "s", value, deadline=deadline)
        elif action in ("volume", "volume-up", "volume-down", "mute"):
            level = self.state.get("volume", 0)
            if action == "volume":
                level = value / 100
            elif action == "mute":
                self.muted, level = (None, self.muted or 0.5) if level == 0 else (level, 0)
            else:
                level = min(1, max(0, level + (0.05 if action == "volume-up" else -0.05)))
            self.set("Volume", "d", f"{level:.2f}", deadline=deadline)
        elif action == "shuffle" and "shuffle" in self.state:
            on = not self.state["shuffle"] if value is None else value == "on"
            self.set("Shuffle", "b", "true" if on else "false", deadline=deadline)
        elif action == "repeat" and "repeat" in self.state:
            order = list(LOOP)
            following = order[(order.index(self.state["repeat"]) + 1) % len(order)]
            self.set("LoopStatus", "s", LOOP[value or following], deadline=deadline)
        else:
            raise Error("This player does not support the action")


class Session:
    """Keep one context per approved plugin and hand out numbered controls."""

    def __init__(self, store, player):
        self.store, self.player = store, player
        self.contexts, self.active, self.names, self.reports = {}, {}, {}, {}
        self.loaded = None
        self.failed = {}

    def refresh(self, state):
        current = version(self.store.path)
        if current == self.loaded:
            return
        profile = self.store.read()
        config = runtime.config(profile)
        approved = {}
        for key, item in profile["items"].items():
            identity = runtime.extension_identity(item)
            if identity and not item.get("web"):
                approved[key] = identity
        for key in list(self.contexts):
            if approved.get(key) != self.active.get(key):
                del self.contexts[key]
                self.reports.pop(key, None)
        self.failed = {k: v for k, v in self.failed.items() if approved.get(k) == self.active.get(k)}
        self.active = approved
        for key in approved:
            item = profile["items"][key]
            self.names[key] = item["name"]
            if key in self.contexts:
                self.contexts[key].configure(config)
            elif key not in self.failed:
                script = self.store.get(item["files"]["main"]).decode("utf-8-sig")
                try:
                    self.contexts[key] = Extension(
                        self.store,
                        key,
                        script,
                        state,
                        source=item["source"],
                        config=config,
                        client="mpris",
                    )
                except ImportError:
                    raise Error("The companion needs quickjs-ng==0.18.0.2") from None
                except Exception as exc:
                    self.failed[key] = str(exc)[:240]
        self.loaded = current

    def step(self, selected=None):
        """Advance every plugin. Return fresh notes."""
        state = self.player.read()
        self.refresh(state)
        notes = []
        for key, plugin in list(self.contexts.items()):
            if state is None:
                state = self.player.read()
            # An approval can be withdrawn while the companion waits for the player.
            if version(self.store.path) != self.loaded:
                break
            control = selected[1] if selected and selected[0] == key else None
            try:
                result = plugin.step(state, control)
            except Exception as exc:
                self.failed[key] = str(exc)[:240]
                del self.contexts[key]
                self.reports.pop(key, None)
                notes.append(f"{self.names[key]}: {exc}"[:240])
                continue
            for cmd in result.pop("commands", []):
                state = None
                try:
                    self.player.control(cmd["action"], cmd.get("value"))
                except Error as exc:
                    result["note"] = str(exc)
            note = result.get("note")
            if note and (control or note != self.reports.get(key, {}).get("note")):
                notes.append(f"{self.names[key]}: {note}")
            self.reports[key] = result
        return notes

    def controls(self):
        return [
            (key, control, label)
            for key, report in self.reports.items()
            for control, label in zip(report["controls"], report["labels"])
        ]


def clean(text):
    # Track titles and plugin labels must not control the terminal.
    return "".join(char if char.isprintable() else " " for char in text)


def menu(session):
    lines, previous = [], None
    for number, (key, _, label) in enumerate(session.controls(), 1):
        if key != previous:
            lines.append("\n" + clean(session.names[key]))
            previous = key
        lines.append(f"  {number:>2}  {clean(label)}")
    for key, error in session.failed.items():
        lines.append(f"\n{clean(session.names[key])}\n      Unavailable: {clean(error)}")
    return "\n".join(lines)


def find(controls, key, label):
    """Locate a listed control again. Its details after the dot can change between updates."""
    own = [row for row in controls if row[0] == key]
    exact = [row for row in own if row[2] == label]
    stem = label.split(" · ")[0]
    similar = [row for row in own if row[2].split(" · ")[0] == stem]
    matches = exact or similar
    return matches[0][:2] if len(matches) == 1 else None


def wait(timeout):
    """Return a typed line, None after the timeout, or False when input has ended."""
    if not select.select([sys.stdin], [], [], timeout)[0]:
        return None
    line = sys.stdin.readline()
    return line.strip().lower() if line else False


def run(store, args):
    if sys.platform != "linux":
        raise Error("The companion uses MPRIS and runs on Linux only")
    running = players()
    if args.list:
        print("\n".join(map(clean, running)) or "No running player found")
        return
    name = choose(args.player, running)
    session = Session(store, Mpris(name))
    notes = session.step()
    if not session.contexts and not session.failed:
        raise Error("No enabled plugin. Install one with aquatune install ... --enable")
    print(f"AquaTune companion · {clean(name)}")
    print("Type a number to use a control, Enter to show the list, q to quit.")
    interactive = redraw = True
    while True:
        for note in notes:
            print("›", clean(note), flush=True)
        if redraw:
            shown = session.controls()
            print(menu(session), flush=True)
        line = selected = None
        if interactive:
            line = wait(0.6)
        else:
            time.sleep(0.6)
        if line is False:
            # Keep background plugins running when started without a terminal.
            interactive, line = False, None
        if line == "q":
            return
        redraw, notes = line is not None, []
        if line:
            if line.isdecimal() and 1 <= int(line) <= len(shown):
                key, _, label = shown[int(line) - 1]
                selected = find(session.controls(), key, label)
                if not selected:
                    notes = ["Controls changed. Choose an action again."]
            else:
                notes = ["Type a number from the list"]
        try:
            notes += session.step(selected)
        except Error as exc:
            if name not in players():
                print(f"{clean(name)} was closed")
                return
            notes.append(str(exc))

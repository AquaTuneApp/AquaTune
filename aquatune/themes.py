# SPDX-License-Identifier: GPL-3.0-only
"""One named palette, two native output formats."""

import configparser
import re

from .core import Error, package_identity, resource

KEYS = (
    "text subtext main sidebar player card shadow selected-row button "
    "button-active button-disabled tab-active notification notification-error misc"
).split()
BUILTINS = {
    "lagoon": "ebfaf6 a0beba 0a1819 071213 0d1f20 172d2f 000000 294944 66ecc0 9df7d6 527775 21413f 306c6a ff787d 647b7a",
    "ember": "fff4e7 d7b9a8 21181c 180f13 291c20 35262b 000000 58383b ff946b ffc18c 8d625b 452f34 8e4533 ff818b a57a65",
    "paper": "252638 565b72 f9f6ef efebe0 f3efe7 e8e6dd b3ac9d d1cee7 5841ad 422e8c a9a2bd e0daef 604498 b7284a 736d8a",
}


def color(value):
    value = value.partition(";")[0].strip().lstrip("#")
    if re.fullmatch("[0-9A-Fa-f]{3}", value):
        value = "".join(c * 2 for c in value)
    if re.fullmatch("[0-9A-Fa-f]{6}", value):
        return "#" + value.lower()
    if re.fullmatch(r"\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}", value):
        rgb = [int(n) for n in value.split(",")]
        if max(rgb) <= 255:
            return "#" + bytes(rgb).hex()
    raise Error(f"Expected a hex or RGB color, found {value!r}")


def schemes(data):
    parser = configparser.ConfigParser(interpolation=None, strict=False, inline_comment_prefixes=(";",))
    try:
        parser.read_string(data.decode("utf-8-sig"))
    except configparser.Error as exc:
        raise Error("Cannot parse color.ini") from exc
    if not parser.sections():
        raise Error("Missing color.ini schemes")
    return {
        s: {k: color(v) for k, v in parser[s].items() if re.fullmatch("[a-z0-9_-]+", k) and v.strip()}
        for s in parser.sections()
    }


def palette(store, p):
    key = p["theme"]
    native = key in BUILTINS
    base = dict(zip(KEYS, ("#" + x for x in BUILTINS[key if native else "lagoon"].split())))
    css = ""
    if not native:
        item = p["items"].get(key, {})
        if item.get("kind") != "theme":
            raise Error(f"Unknown theme {key}")
        choices = schemes(store.get(item["files"]["schemes"]))
        name = next(iter(choices)) if p["scheme"] is None else p["scheme"]
        if name not in choices:
            raise Error(f"Choose a scheme from {', '.join(choices)}")
        base.update(choices[name])
        if "usercss" in item["files"]:
            css = store.get(item["files"]["usercss"]).decode("utf-8-sig")
    elif p["scheme"] is not None:
        raise Error("Built-in themes have one scheme")
    return base, css


def select(store, key, scheme=None, *, identity=None, apply_theme=None):
    changes = {}
    with store.edit(changes) as profile:
        if identity is not None and identity != package_identity(profile["items"][key]):
            raise Error("Package changed. Review it again.")
        profile.update(theme=key, scheme=scheme)
        if apply_theme:
            changes.update(apply_theme(profile))
        else:
            palette(store, profile)


def light(hexcode):
    r, g, b = bytes.fromhex(hexcode[1:])
    return 299 * r + 587 * g + 114 * b > 143000


def spotifast(colors):
    keys = dict(
        window="main",
        panel="sidebar",
        surface="card",
        surface_hover="tab-active",
        surface_active="selected-row",
        outline="misc",
        text="text",
        secondary="subtext",
        dim="button-disabled",
        accent="button",
        accent_hover="button-active",
        danger="notification-error",
        shadow="shadow",
    )
    result = {role: colors[k] for role, k in keys.items()}
    result["on_accent"] = "#101115" if light(colors["button"]) else "#ffffff"
    return {"base": "light" if light(colors["main"]) else "dark", "colors": result}


def spotify(colors, extra):
    variables = []
    for name, code in colors.items():
        rgb = ",".join(map(str, bytes.fromhex(code[1:])))
        variables.extend((f"--spice-{name}:{code};", f"--spice-rgb-{name}:{rgb};"))
    return ":root{" + "".join(variables) + "}\n" + resource("theme.css") + "\n" + extra

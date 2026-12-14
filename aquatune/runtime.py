# SPDX-License-Identifier: GPL-3.0-only
"""Browser-side compatibility layer for Spotify and the native web extension host."""

from . import __version__
from .core import package_identity, resource

LIBRARIES = ("react", "react-dom", "react-dom-server-legacy.browser")


def extension_identity(item):
    if item and item.get("kind") == "extension" and item.get("enabled"):
        return package_identity(item), item.get("web"), item.get("module")


def config(profile):
    items = profile["items"]
    theme = items.get(profile["theme"], {})
    return {
        "version": __version__,
        "current_theme": theme.get("name", profile["theme"]),
        "color_scheme": (
            next(iter(theme.get("schemes", [])), "") if profile["scheme"] is None else profile["scheme"]
        ),
        "extensions": [
            item["name"] for item in items.values() if item["kind"] == "extension" and item["enabled"]
        ],
        "custom_apps": [],
    }


def browser():
    try:
        libs = "\n".join(resource(name + ".production.min.js") for name in LIBRARIES)
    except FileNotFoundError:
        # An unbuilt source checkout can still run the lightweight bridge.
        libs = ""
    return "\n".join(
        (
            resource("sdk.js"),
            resource("bridge.js"),
            "(() => { const vendor = {}; (function(self, module, exports, define) {",
            libs,
            "}).call(vendor, vendor);",
            resource("browser.js"),
            "})();",
        )
    )

# SPDX-License-Identifier: GPL-3.0-only
"""Browser-side compatibility layer for Spotify and the native web extension host."""

from .core import resource

LIBRARIES = ("react", "react-dom", "react-dom-server-legacy.browser")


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

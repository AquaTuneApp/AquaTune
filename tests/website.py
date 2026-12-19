# SPDX-License-Identifier: GPL-3.0-only
"""Exercise the installation instructions in Chromium. Optionally pass the deployed URL."""

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = sys.argv[1] if len(sys.argv) > 1 else (ROOT / "site/index.html").as_uri()
RAW = "https://raw.githubusercontent.com/AquaTuneApp/AquaTune/main/"
COMMANDS = {
    "Windows": f"iwr -useb {RAW}install.ps1 | iex",
    "Linux": f"curl -fsSL {RAW}install.sh | sh",
}


def check(page):
    page.goto(URL, wait_until="networkidle")
    page.wait_for_selector("#bars i")
    for width in (1440, 1024, 840, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 800})
        for platform, command in COMMANDS.items():
            tab = page.get_by_role("tab", name=platform)
            tab.click()
            assert tab.get_attribute("aria-selected") == "true"
            assert page.get_by_role("tabpanel").count() == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.evaluate("window.copied = null")
            page.get_by_role("button", name="Copy install command").click()
            page.wait_for_function("window.copied !== null")
            assert page.evaluate("window.copied") == command
            assert page.get_by_role("status").filter(has_text="Copied").count() == 1
            filename = "install.ps1" if platform == "Windows" else "install.sh"
            assert page.get_by_role("link", name="Review script").get_attribute("href") == (
                "https://github.com/AquaTuneApp/AquaTune/blob/main/" + filename
            )
    page.get_by_role("tab", name="Linux").press("ArrowLeft")
    windows = page.get_by_role("tab", name="Windows")
    assert windows.get_attribute("aria-selected") == "true"
    assert windows.evaluate("tab => tab === document.activeElement")
    page.evaluate("() => { navigator.clipboard.writeText = async () => { throw Error('denied') }; }")
    page.locator("#copy-command").click()
    assert page.evaluate("getSelection().toString()") == COMMANDS["Windows"]
    page.get_by_role("button", name="−10 s").click()
    assert page.locator("#time").inner_text() == "0:25"


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(reduced_motion="reduce")
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.add_init_script("""
        Object.defineProperty(navigator, "clipboard", {
            value: {writeText: async text => {window.copied = text;}}
        });
    """)
    check(page)
    assert not errors, errors
    browser.close()
print("PASS install tabs, copied commands, fallback selection, keyboard, mobile and demo")

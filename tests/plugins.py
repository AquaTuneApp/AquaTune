# SPDX-License-Identifier: GPL-3.0-only
"""Run the bundled plugins from the built archive on fixture Spotify markup in Chromium."""

import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from aquatune import clients, market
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
PAGE = b"""<!doctype html><body><div id="main"><button aria-label="Home">Home</button>
<div><main style="height:480px"><div>Library</div></main></div>
<footer data-testid="now-playing-bar" style="position:fixed;bottom:0;left:0;right:0;height:72px"><div data-testid="now-playing-widget">
<a data-testid="context-item-link" href="/track/t0">Song 0</a>
<span data-testid="context-item-info-artist">Band</span></div>
<button data-testid="control-button-playpause" data-paused="false">P</button>
<button data-testid="control-button-shuffle" aria-checked="false">S</button>
<button data-testid="control-button-skip-forward">N</button>
<span data-testid="playback-position">0:35</span><span data-testid="playback-duration">3:00</span>
<div data-testid="playback-progressbar"><input type="range" max="180" step="5" value="35"></div>
<div data-testid="volume-bar"><input type="range" max="1" step="0.1" value="0.5"></div>
</footer></div><script>
const get = id => document.querySelector('[data-testid="' + id + '"]');
let song = 0;
get("control-button-skip-forward").onclick = () => {
  song++;
  get("context-item-link").textContent = "Song " + song;
  get("context-item-link").href = "/track/t" + song;
  get("context-item-info-artist").textContent = song === 2 ? "Band" : "Someone";
};
get("control-button-playpause").onclick = event =>
  event.target.dataset.paused = event.target.dataset.paused === "false" ? "true" : "false";
get("control-button-shuffle").onclick = event => event.target.setAttribute("aria-checked", "true");
get("playback-progressbar").firstChild.oninput = event =>
  get("playback-position").textContent =
    Math.floor(event.target.value / 60) + ":" + String(event.target.value % 60).padStart(2, "0");
</script></body>"""

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    store = Store(Path(folder))
    for name in NAMES:
        market.install_source(str(ROOT), name).save(store, enable=True)
    assets = clients.assets(store, store.read())
    html = clients.insert(PAGE, assets)

    def respond(route):
        url = route.request.url
        path = url.rsplit("/", 1)[-1]
        if url == "https://player.invalid/index.html":
            route.fulfill(content_type="text/html", body=html)
        elif url.startswith("https://player.invalid/") and path in assets:
            kind = "text/css" if path.endswith(".css") else "text/javascript"
            route.fulfill(content_type=kind, body=assets[path])
        else:
            route.abort()

    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)
    page.route("**/*", respond)
    page.goto("https://player.invalid/index.html")

    def press(label):
        page.wait_for_function(
            "label => [...document.querySelectorAll('.sf-action')].some(b => b.textContent.trim() === label)",
            arg=label,
        )
        page.evaluate(
            "label => [...document.querySelectorAll('.sf-action')]"
            ".find(b => b.textContent.trim() === label).click()",
            label,
        )

    def expect(name, text):
        page.wait_for_function("([id, text]) => get(id).textContent === text", arg=[name, text])

    page.wait_for_function("AquaTune.supports('player.like')")
    page.evaluate("get('playback-position').textContent = '0:37'")
    page.wait_for_function("AquaTune.supports('player')")
    page.wait_for_timeout(1200)
    press("+30 s")
    expect("playback-position", "1:07")
    page.evaluate("get('playback-position').textContent = '1:05'")
    page.wait_for_timeout(1200)
    press("Save this moment")
    press("Restart track")
    expect("playback-position", "0:00")
    press("Go to 1:05")
    expect("playback-position", "1:05")
    # Spotify's own slider moves in steps of 10%. Every smaller change has to survive that.
    for label, volume in (("−5%", 45), ("−1%", 44), ("+1%", 45), ("+5%", 50)):
        press("Volume " + label)
        page.wait_for_function(
            "value => Math.round(get('volume-bar').firstChild.value * 100) === value", arg=volume
        )
        press(f"Remember {volume}%")
    press("Loop · set A")
    press("+10 s")
    expect("playback-position", "1:15")
    press("Loop · set B")
    expect("playback-position", "1:05")
    page.wait_for_timeout(1600)
    press("+30 s")
    expect("playback-position", "1:05")
    press("Never play this artist")
    expect("context-item-link", "Song 1")
    press("Loop · set A")
    page.evaluate("get('control-button-skip-forward').click()")
    expect("context-item-link", "Song 3")
    press("Sleep after this track")
    page.evaluate("get('control-button-skip-forward').click()")
    page.wait_for_function("get('control-button-playpause').dataset.paused === 'true'")
    assert page.evaluate("song") == 4
    menu = page.locator("#aquatune-menu")
    page.locator("#aquatune-panel summary").click()
    for size in ((1920, 1080), (1280, 720), (800, 600), (420, 480)):
        page.set_viewport_size({"width": size[0], "height": size[1]})
        page.wait_for_timeout(300)
        box = menu.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= size[0], (size, box)
        assert box["y"] >= 0 and box["y"] + box["height"] <= size[1] - 72, (size, box)
        for button in (menu.locator("button").first, menu.locator("button:visible").last):
            button.scroll_into_view_if_needed()
            button.click(trial=True)
        assert menu.locator("section:visible h4").count() == len(NAMES)
        if os.getenv("SCREENSHOTS"):
            menu.evaluate("node => node.scrollTop = 0")
            page.screenshot(path=f"{os.environ['SCREENSHOTS']}/menu-{size[0]}.png")
    assert not errors, errors
    browser.close()
    print("PASS all bundled plugins together in Chromium")

# SPDX-License-Identifier: GPL-3.0-only
"""Check Aqua Lyrics and Quiet Ads from the built archive on fixture Spotify markup in Chromium."""

import json
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from aquatune import clients, market
from aquatune.core import Store

ROOT = Path(__file__).resolve().parents[1]
PAGE = b"""<!doctype html><body><div id="main"><button aria-label="Home">Home</button>
<div><main style="height:480px"><div>Library</div><div data-testid="home-ads-container">Ad</div></main></div>
<footer data-testid="now-playing-bar" data-testadtype="ad-type-none" style="position:fixed;bottom:0;left:0;right:0;height:72px"><div data-testid="now-playing-widget">
<a data-testid="context-item-link" href="/track/t0">Song 0</a>
<span data-testid="context-item-info-artist">Band</span></div>
<button data-testid="control-button-playpause" data-paused="false">P</button>
<button data-testid="control-button-shuffle" aria-checked="false">S</button>
<button data-testid="control-button-skip-forward">N</button>
<div><button data-testid="lyrics-button">L</button><button data-testid="queue-button">Q</button></div>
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

WORDS = """version: "1.0"
metadata:
  title: Song 0
lines:
- text: "Blue water \\"here\\""
  start_ms: 1000
  end_ms: 3000
  words:
  - text: "Blue "
    start_ms: 1000
    end_ms: 1600
  - text: "water "
    start_ms: 1600
    end_ms: 2400
  - text: "\\"here\\""
    start_ms: 2400
    end_ms: 3000
- text: 'It''s a test'
  start_ms: 35000
  end_ms: 38000
  words:
  - text: "It's "
    start_ms: 35000
    end_ms: 36000
  - text: "a "
    start_ms: 36000
    end_ms: 36500
  - text: "test"
    start_ms: 36500
    end_ms: 38000
- text: Third line
  start_ms: 60000
  end_ms: 62000
plain: |
  Blue water
"""
LINES = "[00:01.00]First <b>line</b>\n[00:20.50]Second line\n[01:00.00]Third line"
requests = []


def lyrics(url):
    query = {key: value[0] for key, value in parse_qs(urlsplit(url).query).items()}
    requests.append((urlsplit(url).path, query))
    title = query["track_name"]
    if "/get" in url and title == "Song 0":
        return {"hasWordSync": True, "lyricsfile": WORDS, "syncedLyrics": LINES, "duration": 180}
    if "/get" in url and title == "Song 1":
        return {
            "hasWordSync": True,
            "lyricsfile": "lines:\n- text: |\n",
            "syncedLyrics": LINES,
            "duration": 180,
        }
    if "/get" in url and title == "Song 3":
        return {"instrumental": True, "duration": 180}
    if "/search" in url and title == "Song 2":
        return [
            {"syncedLyrics": "[00:01.00]Wrong length", "duration": 240},
            {"syncedLyrics": "[00:01.00]From search", "duration": 181},
        ]
    return [] if "/search" in url else None


with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    store = Store(Path(folder))
    for name in ("Aqua Lyrics", "Quiet Ads"):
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
        elif url.startswith("https://lrclib.net/api/"):
            data = lyrics(url)
            route.fulfill(
                status=404 if data is None else 200,
                content_type="application/json",
                headers={"access-control-allow-origin": "*"},
                body=json.dumps(data),
            )
        else:
            route.abort()

    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)
    page.route("**/*", respond)
    page.goto("https://player.invalid/index.html")

    def wait(script, arg=None):
        page.wait_for_function(script, arg=arg)

    def press(label):
        wait(
            "label => [...document.querySelectorAll('.sf-action')].some(b => b.textContent === label)",
            label,
        )
        page.evaluate(
            "label => [...document.querySelectorAll('.sf-action')].find(b => b.textContent === label).click()",
            label,
        )

    def active(text):
        wait("text => document.querySelector('.aqua-lyrics-line.active')?.textContent === text", text)

    def next_song():
        page.evaluate("get('control-button-skip-forward').click()")

    # Quiet Ads
    volume = "Math.round(get('volume-bar').firstChild.value * 100)"
    mark = "kind => get('now-playing-bar').dataset.testadtype = 'ad-type-' + kind"
    wait("getComputedStyle(get('home-ads-container')).display === 'none'")
    page.evaluate(mark, "ad")
    wait(volume + " === 0")
    page.evaluate(mark, "none")
    wait(volume + " === 50")
    page.evaluate("get('volume-bar').firstChild.value = 0.8")
    page.evaluate(mark, "ad")
    wait(volume + " === 0")
    page.evaluate("get('volume-bar').firstChild.value = 0.2")
    page.evaluate(mark, "none")
    page.wait_for_timeout(1200)
    assert page.evaluate(volume) == 20
    press("Quiet ads · on")
    wait("getComputedStyle(get('home-ads-container')).display !== 'none'")
    page.evaluate(mark, "ad")
    page.wait_for_timeout(1200)
    assert page.evaluate(volume) == 20
    page.evaluate(mark, "none")

    # Aqua Lyrics
    assert not requests, "Lyrics are requested only while the page is open"
    bar = page.locator('button[aria-label="Aqua Lyrics"]')
    bar.wait_for()
    wait("get('lyrics-button').previousElementSibling?.ariaLabel === 'Aqua Lyrics'")
    bar.click()
    active("It's a test")
    assert bar.get_attribute("aria-pressed") == "true"
    assert requests == [("/api/get", {"track_name": "Song 0", "artist_name": "Band", "duration": "180"})]
    page.evaluate("get('playback-position').textContent = '0:36'")
    wait("document.querySelector('.active .word').style.getPropertyValue('--p') === '106.0'")
    last = "Number(document.querySelector('.active .word:last-child').style.getPropertyValue('--p'))"
    wait(last + " > 0")
    assert page.evaluate(last) < 100
    page.wait_for_timeout(700)
    assert page.evaluate(
        """() => { const r = document.querySelector('.active').getBoundingClientRect();
        const s = document.querySelector('.aqua-lyrics').getBoundingClientRect();
        return r.top >= s.top && r.bottom <= s.bottom; }"""
    )
    if os.getenv("SCREENSHOTS"):
        page.screenshot(path=os.environ["SCREENSHOTS"] + "/lyrics.png")
    page.evaluate("document.querySelectorAll('.aqua-lyrics-line')[2].click()")
    page.wait_for_function("get('playback-position').textContent === '1:00'")
    active("Third line")
    next_song()
    wait("document.querySelector('.aqua-lyrics-line')?.textContent === 'First <b>line</b>'")
    active("Third line")
    assert page.locator(".aqua-lyrics-line .word, .aqua-lyrics-line b").count() == 0
    next_song()
    active("From search")
    next_song()
    page.get_by_text("♪ Instrumental").wait_for()
    next_song()
    page.get_by_text("No lyrics found for this track").wait_for()
    page.get_by_role("button", name="← Back").click()
    wait("!document.querySelector('.aqua-lyrics')")
    assert bar.get_attribute("aria-pressed") != "true"
    bar.click()
    page.locator(".aqua-lyrics").wait_for()
    bar.click()
    wait("!document.querySelector('.aqua-lyrics')")
    press("Lyrics")
    page.locator(".aqua-lyrics").wait_for()
    page.get_by_role("button", name="← Back").click()
    wait("!document.querySelector('.aqua-lyrics')")
    count = len(requests)
    next_song()
    page.wait_for_timeout(600)
    assert len(requests) == count
    assert not errors, errors
    browser.close()
    print("PASS lyrics page and quiet ads in Chromium")

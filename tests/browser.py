# SPDX-License-Identifier: GPL-3.0-only
"""Offline integration test against the built archive. Requires Python Playwright."""

import hashlib
import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from marketplace import exercise

from aquatune import clients, develop, market
from aquatune.core import Store

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    store = Store(Path(folder))
    assets = clients.assets(store, store.read())
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
    exercise(browser)
    page = browser.new_page(viewport={"width": 1130, "height": 725})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(5000)
    html = clients.insert(
        b"""<!doctype html><body><button aria-label="Home">Home</button>
        <nav>Library</nav><main style="position:absolute;top:70px;left:200px;right:15px;bottom:74px"><div>Welcome</div></main>
        <footer style="position:absolute;bottom:0">Playing</footer></body>""",
        assets,
    )

    def respond(route):
        url = route.request.url
        path = url.rsplit("/", 1)[-1]
        if url == "https://player.invalid/index.html":
            route.fulfill(content_type="text/html", body=html)
        elif url.startswith("https://player.invalid/") and path in assets:
            route.fulfill(
                content_type="text/css" if path.endswith(".css") else "text/javascript",
                body=assets[path],
            )
        elif url.startswith("https://api.github.com/search/"):
            route.fulfill(
                json={
                    "items": [
                        {"full_name": "example/widget", "description": "Example", "stargazers_count": 42}
                    ]
                },
                headers={"Access-Control-Allow-Origin": "*"},
            )
        else:
            route.abort()

    page.route("**/*", respond)
    page.goto("https://player.invalid/index.html")
    digest = page.evaluate("""async () => {
      const req = AquaTuneCatalog.request;
      const inspect = bytes => req('inspect',{file:new File([bytes],"test.js")});
      const bom = await inspect(new Uint8Array([239,187,191,47,47]));
      await req("discard",{ticket:bom.ticket});
      const invalid = await inspect(new Uint8Array([255])).then(()=>false,()=>true);
      const oversized = await inspect(new Uint8Array(4194305)).then(()=>false,()=>true);
      return [bom.files.main,invalid,oversized];
    }""")
    assert digest == [hashlib.sha256(b"\xef\xbb\xbf//").hexdigest(), True, True]
    assert page.evaluate("""async () => {
      const old = window.fetch;
      try {
        const search = () => AquaTuneCatalog.request("search",{query:"",kind:"extension",page:1});
        const full = new TextEncoder().encode('{"items":[]}'.padEnd(4194304));
        window.fetch = async () => new Response(full);
        const result = await search();
        let cancelled = false;
        window.fetch = async () => new Response(new ReadableStream({
            start(controller) {
              controller.enqueue(full);
              controller.enqueue(new Uint8Array([32]));
            },
            cancel() {cancelled = true;}
        }));
        const error = await search().then(()=>"",e=>e.message);
        return [result.length, error, cancelled];
      } finally {window.fetch = old;}
    }""") == [0, "Package exceeds 4 MiB", True]
    page.locator("#aquatune-marketplace").click()
    iframe = page.frame_locator("main #aquatune-store iframe")
    iframe.locator("article").first.wait_for()
    assert page.locator("#aquatune-store").evaluate("e=>e.tagName==='SECTION' && !e.closest('dialog')")
    assert page.locator("main iframe").bounding_box()["height"] > 500
    assert page.locator("footer").is_visible() and page.locator("nav").is_visible()
    iframe.locator("[data-tab=snippets]").click()
    iframe.locator("#css-input").fill("footer { font-weight: 800; }")
    iframe.locator("#css-save").click()
    page.wait_for_function("document.querySelector('#aquatune-snippets')")
    assert page.locator("footer").evaluate("e=>getComputedStyle(e).fontWeight") == "800"
    iframe.locator("#css-clear").click()
    page.wait_for_function("!document.querySelector('#aquatune-snippets')")
    page.locator("[aria-label=Home]").click()
    assert page.locator("main iframe").count() == 0
    page.locator("#aquatune-marketplace").click()
    iframe.locator("article").first.wait_for()
    page.evaluate("history.back()")
    page.wait_for_function("!document.querySelector('main iframe')")
    result = page.evaluate("""async () => {
      const req=AquaTuneCatalog.request;
      const code='Spicetify.Events.platformLoaded.on(()=>{window.readyChecked=Spicetify.ReactDOMServer.renderToStaticMarkup(Spicetify.ReactJSX.jsx("b",{children:"ok"}))});';
      const a=await req("inspect",{file:new File([code],"One.mjs")});
      const b=await req("inspect",{file:new File([code],"Two.mjs")});
      await req("install",{ticket:a.ticket});
      const p=await req("profile",{});
      return [a.ticket!==b.ticket, Object.values(p.items)[0].name, p.downloads[b.ticket].name];
    }""")
    assert result == [True, "One", "Two"]
    page.reload()
    page.wait_for_function("window.readyChecked==='<b>ok</b>'")
    assert page.evaluate("Spicetify.Config.extensions") == ["One"]
    page.evaluate("""() => {
      const key='aquatune.catalog.v1', data=JSON.parse(localStorage.getItem(key));
      data.items.col={kind:"theme",name:"Test",schemes:["A"],notes:[],content:{schemes:"[A]\\nmain=12, 34, 56\\nbutton=abc;\\n",usercss:"main {--test-css:1}"}};
      data.theme="col"; data.scheme="A"; localStorage.setItem(key,JSON.stringify(data))
    }""")
    page.reload()
    assert (
        page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--spice-main')")
        == "#0c2238"
    )
    assert (
        page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--spice-rgb-main')")
        == "12,34,56"
    )
    assert (
        page.evaluate("getComputedStyle(document.querySelector('main')).getPropertyValue('--test-css')")
        == "1"
    )
    page.evaluate("AquaTuneCatalog.request('theme',{id:'lagoon'})")
    page.reload()
    assert (
        page.evaluate("getComputedStyle(document.querySelector('main')).getPropertyValue('--test-css')")
        == ""
    )
    # Generate and install through the Python path, then exercise the production Spotify script.
    project = Path(folder) / "rewind-ten"
    develop.create("extension", project)
    market.install_source(str(project)).save(store, enable=True)
    assets = clients.assets(store, store.read())
    html = clients.insert(
        b"""<!doctype html><body><div id="main"><button aria-label="Home">Home</button>
        <div><main style="height:480px"><div>Library</div></main></div>
        <footer data-testid="now-playing-bar">
        <div data-testid="now-playing-widget"></div>
        <span data-testid="playback-position">0:35</span>
        <span data-testid="playback-duration">3:00</span>
        <div data-testid="playback-progressbar"><input type="range" max="180" value="35"></div>
        <div><button data-testid="lyrics-button">Lyrics</button></div>
        </footer></div></body>""",
        assets,
    )
    page.reload()
    assert page.evaluate("[AquaTune.apiVersion,AquaTune.client,AquaTune.supports('ui.page')]") == [
        1,
        "spotify",
        True,
    ]
    page.locator("#aquatune-panel summary").click()
    page.get_by_role("button", name="Select a track").click()
    assert page.locator("footer input").input_value() == "35"
    assert page.get_by_text("Select a track first").is_visible()
    page.evaluate("""() => {
      document.querySelector('[data-testid=now-playing-widget]').innerHTML =
        '<a href="/track/demo" data-testid="context-item-link">Demo</a>';
    }""")
    rewind = page.get_by_role("button", name="−10 s")
    rewind.click()
    assert page.locator("footer input").input_value() == "25"
    assert page.get_by_text("Demo · 25 s").is_visible()
    rewind.evaluate("""button => {
      document.querySelector('[data-testid=playback-position]').textContent='0:03';
      document.querySelector('[data-testid=context-item-link]').href='/track/next';
      button.click();
    }""")
    assert page.locator("footer input").input_value() == "0"
    assert rewind.evaluate("""button => {
        let skips = 0;
        const next = document.createElement("button");
        next.dataset.testid = "control-button-skip-forward";
        next.onclick = () => skips++;
        document.querySelector("footer").append(next);
        const {Player} = Spicetify;
        Player.addEventListener("onprogress", Player.next);
        document.querySelector('[data-testid=playback-position]').textContent = '0:36';
        button.click();
        Player.removeEventListener("onprogress", Player.next);
        next.remove();
        return [skips, document.querySelector("footer input").value];
    }""") == [1, "0"]
    page.evaluate("""() => {
      window.closedPages = 0;
      window.disposeTest = AquaTune.register({id:"page-test", setup({ui}) {
        ui.page({label:"Track notes", render(el) {
          el.textContent="My notes";
          return () => window.closedPages++;
        }});
      }});
    }""")
    page.get_by_role("button", name="Track notes").click()
    assert page.get_by_text("My notes").is_visible() and page.locator("footer").is_visible()
    page.evaluate("history.back()")
    page.wait_for_function("closedPages === 1")
    assert page.get_by_text("Library").is_visible()
    page.evaluate("history.forward()")
    page.get_by_text("My notes").wait_for()
    page.evaluate("disposeTest()")
    assert page.evaluate("closedPages") == 2
    assert page.get_by_text("Track notes").count() == 0
    assert page.locator(".Root .Root__main-view main").count() == 1
    assert page.locator(".Root__now-playing-bar .main-nowPlayingWidget-nowPlaying").count() == 1
    assert not page.locator("#aquatune-panel").evaluate("menu=>menu.open")
    page.evaluate("""() => {
      const action = document.createElement("button");
      action.textContent = "15 min";
      action.onclick = () => { Spicetify.Player.pause(); Spicetify.PopupModal.hide(); };
      new Spicetify.Playbar.Button("Timer", "clock", self => {
        Spicetify.PopupModal.display({title:"Timer", content:action});
        self.deregister();
      });
    }""")
    page.get_by_role("button", name="Timer").click()
    modal = page.get_by_role("dialog", name="Timer")
    assert modal.is_visible() and modal.bounding_box()["width"] >= 300
    modal.get_by_role("button", name="15 min").click()
    assert not modal.is_visible()
    page.evaluate("""() => {
      const {Playbar, Platform, Keyboard} = Spicetify;
      const history = Platform.History;
      window.visits = [];
      window.removeVisits = history.listen(({location}, action) => visits.push([location.pathname, action]));
      window.clockButton = new Playbar.Button("Track time", "clock", self => {
        self.active = true;
        self.label = "Go back";
        history.push({pathname:"/TrackTime", search:"?track=demo", hash:"#time", state:{pos:3}});
      });
      window.widget = new Playbar.Widget("Custom widget", "clock");
      Keyboard.registerImportantShortcut({key:Keyboard.KEYS.F11}, () => window.f11Pressed = true);
    }""")
    assert page.locator("footer svg").count() == 2
    assert page.locator("[data-testid=now-playing-widget] button").count() == 1
    page.locator("footer").get_by_role("button", name="Track time").click()
    assert page.url.endswith("/TrackTime?track=demo#time")
    assert page.evaluate("clockButton.active && clockButton.tippy.props.content === 'Go back'")
    assert page.evaluate("Spicetify.Platform.History.location.state.pos") == 3
    page.evaluate("Spicetify.Platform.History.replace('/TrackTime/2')")
    page.evaluate("Spicetify.Platform.History.goBack()")
    page.wait_for_function("location.pathname === '/index.html'")
    assert page.evaluate("visits") == [
        ["/TrackTime", "PUSH"],
        ["/TrackTime/2", "REPLACE"],
        ["/index.html", "POP"],
    ]
    assert page.evaluate("""() => {
      try { Spicetify.Platform.History.push("https://outside.invalid/"); }
      catch { return true; }
      return false;
    }""")
    page.keyboard.press("F11")
    assert page.evaluate("window.f11Pressed")
    page.evaluate("removeVisits(); clockButton.deregister(); widget.deregister()")
    assert page.locator("footer svg").count() == 0
    assert errors == [], errors
    browser.close()
    print("PASS: navigation, storage, module, React, snippets, themes, shared SDK template and pages")

# SPDX-License-Identifier: GPL-3.0-only
"""Offline integration test against the built archive. Requires Python Playwright."""

import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from aquatune import clients
from aquatune.core import Store

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    store = Store(Path(folder))
    assets = clients.assets(store, store.read())
    browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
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
    page.add_init_script("window.Spicetify={Player:{foreign:true}}")
    page.goto("https://player.invalid/index.html")
    assert page.evaluate("!Spicetify.Player.foreign && typeof Spicetify.Player.seek==='function'")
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
      const a=await req("inspect",{name:"One.mjs",code});
      const b=await req("inspect",{name:"Two.mjs",code});
      await req("install",{ticket:a.ticket,activate:true});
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
    assert errors == [], errors
    browser.close()
    print("PASS: in-app navigation, storage, module, React, snippets, theme switching")

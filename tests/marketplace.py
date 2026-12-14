# SPDX-License-Identifier: GPL-3.0-only
"""Run the installed Spotify UI without contacting a client or a package host."""

import tempfile
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from aquatune import clients, market, themes, windows
from aquatune.core import Store, write

PLAYER = "https://player.invalid/"
HTML = b"""<!doctype html><body>
<button aria-label="Home">Home</button>
<main style="height:560px"><div>Library</div></main>
<button data-testid="control-button-repeat" aria-pressed="false">Repeat</button>
</body>"""
PALETTE = "[DEFAULT]\ntext=fff\n[2025]\nmain=abc\n[2024]\nmain=def\n[2025]\nbutton=12,34,56"
SHA = "c" * 40


def context_actions(page):
    page.evaluate("""() => {
        document.querySelector("main").insertAdjacentHTML("beforeend",
            '<a data-testid="context-item-link" href="/track/playing">Playing</a>' +
            '<span data-uri="spotify:track:selected">Selected</span><div role="menu"></div>');
        const {ContextMenu, Player} = Spicetify;
        const record = uris => window.selection = [uris, Player.data.item.uri];
        new ContextMenu.Item("Use track", record).register();
        const child = new ContextMenu.Item("Use grouped track", record);
        new ContextMenu.SubMenu("More", [child]).register();
    }""")
    page.wait_for_function("Spicetify.Player.data?.item.uri === 'spotify:track:playing'")
    menu = page.get_by_role("menu")
    for action, track in (("Use track", "next"), ("Use grouped track", "last")):
        page.locator("[data-uri]").dispatch_event("contextmenu")
        if track == "last":
            menu.locator("summary").click()
            page.locator("[data-testid=context-item-link]").evaluate("a => a.href = '/track/polled'")
            page.wait_for_function("Spicetify.Player.data.item.uri === 'spotify:track:polled'")
        result = menu.get_by_role("button", name=action).evaluate(
            """(button, track) => {
                document.querySelector('[data-testid=context-item-link]').href = '/track/' + track;
                button.click();
                return window.selection;
            }""",
            track,
        )
        assert result == [["spotify:track:selected"], "spotify:track:" + track]
        assert menu.get_by_role("button").count() == 0


def exercise(browser):
    with (
        tempfile.TemporaryDirectory() as folder,
        patch.object(clients, "running", return_value=False),
        patch.object(windows, "private_path", return_value=True),
    ):
        root = Path(folder)
        store = Store(root / "profile")
        apps = root / "Spotify/Apps"
        apps.mkdir(parents=True)
        archive = apps / "xpui.spa"
        with ZipFile(archive, "w") as z:
            z.writestr("index.html", HTML)
        script = root / "source/clock.js"
        write(script, b"window.clock='original'")
        market.install_source(str(script)).save(store)
        theme = root / "ocean"
        write(theme / "color.ini", PALETTE.encode())
        write(theme / "user.css", b"main { --from-theme: applied; }")
        market.install_source(str(theme)).save(store)
        themes.select(store, "ocean")
        assets = {}

        def apply():
            clients.setup(store, apps)
            with ZipFile(archive) as z:
                assets.update({name: z.read(name) for name in z.namelist()})

        apply()
        apply()
        page = browser.new_page()
        page.set_default_timeout(5000)
        errors = []
        pending = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        cors = {"Access-Control-Allow-Origin": "*"}
        raw = f"https://raw.githubusercontent.com/example/widgets/{SHA}/"
        manifest = [
            {"name": "First", "main": "a.js"},
            {"name": "Widgets", "main": "b.js"},
            {"name": "Remote", "schemes": "color.ini"},
        ]

        def respond(route):
            url = route.request.url
            if url.startswith(PLAYER):
                name = url[len(PLAYER) :].split("?")[0]
                types = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
                if name in assets:
                    return route.fulfill(content_type=types[Path(name).suffix], body=assets[name])
            if url.startswith("https://api.github.com/search/repositories?"):
                item = {"full_name": "example/widgets", "stargazers_count": 3}
                return route.fulfill(json={"items": [item]}, headers=cors)
            if url == "https://api.github.com/repos/example/widgets/commits?per_page=1&sha=HEAD":
                return route.fulfill(json=[{"sha": SHA}], headers=cors)
            if url == raw + "manifest.json":
                return route.fulfill(json=manifest, headers=cors)
            if url == raw + "a.js":
                pending.append(route)
                return
            if url == raw + "b.js":
                return route.fulfill(body="window.downloaded='second'", headers=cors)
            if url == raw + "color.ini":
                return route.fulfill(body=PALETTE, headers=cors)
            errors.append("Unexpected request " + url)
            route.abort()

        page.route("**/*", respond)
        page.add_init_script("""if (location.search === '?custom') window.Spicetify = {foreign:true};""")
        page.goto(PLAYER + "index.html?custom")
        assert page.evaluate("Spicetify.foreign && !window.AquaTune")
        assert page.locator("#aquatune-marketplace").count() == 0
        page.goto(PLAYER + "index.html")
        assert page.get_by_role("button", name="Marketplace").count() == 1
        assert page.evaluate("typeof window.clock") == "undefined"
        assert page.evaluate("""() => {
            const api = Spicetify.LocalStorage;
            localStorage.setItem("host", "safe");
            api.set("mine","value");
            const saved = api.get("mine");
            api.remove("mine");
            return [saved, api.get("mine"), typeof api.clear, localStorage.getItem("host")];
        }""") == ["value", None, "undefined", "safe"]

        def colors():
            return page.evaluate("""() => {
                const css = getComputedStyle(document.documentElement);
                return ["main","text","rgb-button"].map(k => css.getPropertyValue("--spice-" + k));
            }""")

        assert colors() == ["#aabbcc", "#ffffff", "12,34,56"]
        css = "getComputedStyle(document.querySelector('main')).getPropertyValue('--from-theme').trim()"
        assert page.evaluate(css) == "applied"
        page.evaluate("""localStorage.setItem("aquatune.catalog.v1",JSON.stringify({
            items:{},overrides:{clock:true},theme:"ocean",scheme:"2024"
        }))""")
        page.reload()
        assert page.evaluate("typeof window.clock") == "undefined"
        assert colors()[0] == "#aabbcc"
        page.evaluate("AquaTuneCatalog.request('enable',{id:'clock'})")
        page.evaluate("AquaTuneCatalog.request('theme',{id:'ocean',scheme:'2024'})")
        page.reload()
        assert page.evaluate("window.clock") == "original"
        assert colors()[0] == "#ddeeff"
        other = root / "other/clock.js"
        write(other, script.read_bytes())
        market.install_source(str(other)).save(store, replace=True)
        write(theme / "user.css", b"main { --from-theme: changed; }")
        market.install_source(str(theme)).save(store, replace=True)
        apply()
        page.reload()
        assert page.evaluate("typeof window.clock") == "undefined"
        assert colors()[0] == "#aabbcc"
        page.evaluate("AquaTuneCatalog.request('enable',{id:'clock'})")
        write(other, b"window.clock='changed'")
        market.install_source(str(other)).save(store, replace=True)
        apply()
        page.reload()
        assert page.evaluate("typeof window.clock") == "undefined"
        page.evaluate("AquaTuneCatalog.request('remove',{id:'clock'})")
        page.evaluate("AquaTuneCatalog.request('theme',{id:'lagoon'})")
        market.install_source(str(script)).save(store, replace=True, enable=True)
        apply()
        page.reload()
        assert page.evaluate("window.clock") == "original"
        assert page.evaluate(css) == ""
        for disabled in (False, None):
            page.evaluate(
                """disabled => {
                const key = 'aquatune.catalog.v1';
                const p = JSON.parse(localStorage.getItem(key));
                p.overrides.clock = disabled;
                localStorage.setItem(key,JSON.stringify(p));
            }""",
                disabled,
            )
            page.reload()
            assert page.evaluate("typeof window.clock") == "undefined"
            assert page.evaluate("""async () => {
                const p = await AquaTuneCatalog.request('profile',{});
                return Object.hasOwn(p.items,'clock');
            }""") is (disabled is False)
        page.evaluate("""() => {
            const button = document.querySelector('[data-testid=control-button-repeat]');
            window.setMode = n => {
                button.setAttribute('aria-pressed', n === 0 ? 'false' : 'true');
                button.ariaLabel = ['Off','Context','Repeat one'][n];
                window.mode = n;
            };
            button.onclick = () => setMode((mode + 1) % 3);
        }""")
        for start in range(3):
            for end in range(3):
                assert (
                    page.evaluate(
                        "([a,b]) => {setMode(a); Spicetify.Player.setRepeat(b); return mode;}",
                        [start, end],
                    )
                    == end
                )
        page.wait_for_function("Spicetify.Player.getRepeat() === 2")
        page.locator("[data-testid=control-button-repeat]").evaluate(
            "button => button.ariaLabel = 'Wiederholen'"
        )
        page.wait_for_function("Spicetify.Player.getRepeat() === undefined")
        page.evaluate("Spicetify.Player.setRepeat(1)")
        assert page.evaluate("mode") == 2
        assert page.get_by_role("status").get_by_text("Repeat mode unavailable: context").is_visible()
        context_actions(page)
        home = page.locator("body > button").first
        for label in ("Početna", "Почетна", None):
            home.evaluate(
                """(button, label) => {
                    if (label) button.ariaLabel = label;
                    else {
                        button.removeAttribute("aria-label");
                        button.dataset.testid = "home-link";
                    }
                }""",
                label,
            )
            page.locator("#aquatune-marketplace").click()
            assert page.locator("main iframe").is_visible()
            home.click()
            assert page.locator("main iframe").count() == 0
            assert page.get_by_text("Library", exact=True).is_visible()
        page.locator("#aquatune-marketplace").click()
        frame = page.frame_locator("main iframe")
        download = frame.locator("article button")
        dialog = frame.get_by_role("dialog")
        download.click()
        with page.expect_request(raw + "a.js"):
            dialog.locator(".row").filter(has_text="First").get_by_role("button").click()
        frame.locator("#close").click()
        download.click()
        dialog.locator(".row").filter(has_text="Widgets").get_by_role("button").click()
        dialog.get_by_role("heading", name="Widgets").wait_for()
        pending.pop().fulfill(body="window.downloaded='first'", headers=cors)
        page.wait_for_function("""async () => {
            const p = await AquaTuneCatalog.request("profile",{});
            return Object.keys(p.downloads).length === 2;
        }""")
        assert dialog.get_by_role("heading", name="Widgets").is_visible()
        dialog.get_by_role("button", name="Continue browsing").click()
        page.reload()
        assert page.evaluate("typeof window.downloaded") == "undefined"
        page.locator("main iframe").wait_for()
        frame.locator("[data-tab=library]").click()
        frame.locator('#packages .row:has(b:text-is("Widgets"))').get_by_role(
            "button", name="Install"
        ).click()
        with page.expect_navigation():
            dialog.get_by_role("button", name="Install & restart").click()
        page.wait_for_function("window.downloaded === 'second'")
        frame.locator("[data-kind=extension]").click()
        download.click()
        dialog.locator(".row").filter(has_text="First").wait_for()
        frame.locator("#close").click()
        frame.locator("[data-kind=theme]").click()
        download.click()
        dialog.get_by_role("heading", name="Remote").wait_for()
        with page.expect_navigation():
            dialog.get_by_role("button", name="Install & restart").click()
        assert colors() == ["#aabbcc", "#ffffff", "12,34,56"]
        manifest.append({"name": "First", "main": "another.js"})
        frame.locator("[data-kind=extension]").click()
        download.click()
        dialog.get_by_text("Duplicate package names in manifest.json").wait_for()
        frame.locator("#close").click()
        manifest[:] = [{"name": "External", "main": "https://example.github.io/widgets/unsafe.js"}]
        download.click()
        dialog.get_by_text("Invalid package path").wait_for()
        assert errors == [], errors
        page.close()

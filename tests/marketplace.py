# SPDX-License-Identifier: GPL-3.0-only
"""Run the installed Spotify UI without contacting a client or a package host."""

import tempfile
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from aquatune import clients, market, runtime, themes, windows
from aquatune.core import Store, encode, resource, write

PLAYER = "https://player.invalid/"
HTML = b"""<!doctype html><body>
<button aria-label="Home">Home</button>
<main style="height:560px"><div>Library</div></main>
<button data-testid="control-button-repeat" aria-pressed="false">Repeat</button>
</body>"""
PALETTE = "[DEFAULT]\ntext=fff\n[2025]\nmain=abc\n[2024]\nmain=def\n[2025]\nbutton=12,34,56"
SHA = "c" * 40
WIDGETS = "window.downloaded='second'; window.runs = (window.runs || 0) + 1;"


def web_host_actions(browser):
    page = browser.new_page()
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=resource("host.html")))
    page.goto("https://host.invalid/")
    page.add_script_tag(content=runtime.browser())
    page.add_script_tag(content=resource("host.js"))
    page.evaluate(
        """script => {
            window.sent = [];
            window.webkit = {messageHandlers:{player:{postMessage: msg => sent.push(JSON.parse(msg))}}};
            window.first = {connected:true, title:"First", position:35000, duration:180000};
            startExtension({name:"Rewind", notes:[], content:{main:script}}, {}, first, {});
            window.changes = [];
            Spicetify.Player.addEventListener("songchange", () => changes.push(Spicetify.Player.data?.item.name));
        }""",
        resource("starter.js").replace("__PLUGIN_ID__", "rewind-ten"),
    )
    rewind = page.get_by_role("button", name="−10 s")
    rewind.click()
    page.evaluate("updatePlayer(first, {}, false)")
    assert page.evaluate("sent.splice(0)") == [{"action": "refresh"}]
    page.evaluate("updatePlayer({...first,title:'Second',position:0}, {}, true)")
    assert page.evaluate("sent.splice(0)") == [{"action": "seek-to", "value": 0}]
    rewind.click()
    page.evaluate("updatePlayer({connected:false,error:'Read timed out'}, {}, true)")
    assert page.locator("#title").inner_text() == "Read timed out"
    page.evaluate("updatePlayer({...first,title:'Second'}, {}, false)")
    assert page.evaluate("changes") == ["Second"]
    assert page.evaluate("sent.splice(0)") == [{"action": "refresh"}]
    rewind.click()
    page.evaluate("updatePlayer({...first,title:'Second'}, {}, true)")
    assert page.evaluate("sent.splice(0)") == [{"action": "refresh"}, {"action": "seek-to", "value": 25}]
    page.evaluate("""() => {
        Spicetify.Keyboard.registerShortcut("Enter", () => {
            Spicetify.Player.pause();
            return false;
        });
        Spicetify.Player.addEventListener("onprogress", () => {
            if (Spicetify.Player.getProgress() === 36000) Spicetify.Player.next();
        });
    }""")
    page.locator("#play").press("Enter")
    assert page.evaluate("sent.splice(0)") == [{"action": "pause"}]
    rewind.click()
    page.evaluate("updatePlayer({...first,position:36000}, {}, true)")
    assert page.evaluate("sent.splice(0)") == [{"action": "refresh"}, {"action": "next"}]
    assert "Choose an action again" in page.locator("#notice").inner_text()
    page.evaluate("""() => {
        const {ContextMenu, Player} = Spicetify;
        const child = new ContextMenu.Item("Use current", uris => Player.playUri(uris[0]));
        new ContextMenu.SubMenu("More", [child]).register();
        updatePlayer({...first,uri:"spotify:track:first"}, {}, false);
    }""")
    page.locator("summary").click()
    page.get_by_role("button", name="Use current").click()
    page.evaluate("updatePlayer({...first,uri:'spotify:track:second'}, {}, true)")
    assert page.evaluate("sent.splice(0)") == [
        {"action": "refresh"},
        {"action": "play-uri", "value": "spotify:track:second"},
    ]
    page.evaluate("updatePlayer({connected:true,playing:false}, {}, false)")
    assert page.get_by_role("button", name="Select a track").is_visible()
    page.evaluate("""() => {
        window.queued = new Spicetify.Playbar.Button("Queued", "clock", Spicetify.Player.next);
    }""")
    for change in (
        "queued.onClick = Spicetify.Player.previous",
        "queued.disabled = true",
        "queued.deregister()",
    ):
        page.evaluate("queued.disabled = false")
        page.get_by_role("button", name="Queued").click()
        page.evaluate("() => {" + change + ";}")
        page.evaluate("updatePlayer(first, {}, true)")
        assert page.evaluate("sent.splice(0)") == [{"action": "refresh"}]
    page.close()


def context_actions(page):
    page.evaluate("""() => {
        document.querySelector("main").insertAdjacentHTML("beforeend",
            '<div data-testid="now-playing-widget">' +
            '<a data-testid="context-item-link" href="/track/playing">Playing</a></div>' +
            '<span id="explicit" data-uri="spotify:track:selected">Selected</span>' +
            '<a id="track" href="/track/selected?source=playlist">Track</a>' +
            '<a id="episode" href="/episode/podcast">Episode</a>' +
            '<span data-uri="spotify:track:outer"><a id="nested" href="/other">Nested</a></span>' +
            '<div role="menu"></div>');
        const {ContextMenu, Player, URI} = Spicetify;
        const record = uris => window.selection = [uris, Player.data.item.uri];
        new ContextMenu.Item("Use track", record).register();
        const child = new ContextMenu.Item("Use grouped track", record);
        const only = new ContextMenu.Item("Track only", record, uris => URI.isTrack(uris[0]));
        new ContextMenu.SubMenu("More", [child, only]).register();
    }""")
    page.wait_for_function("Spicetify.Player.data?.item.uri === 'spotify:track:playing'")
    panel = page.locator("#aquatune-panel")
    for action, path, expected in (
        ("Use track", "/track/second", "spotify:track:second"),
        ("Use grouped track", "/episode/third", "spotify:episode:third"),
    ):
        result = panel.get_by_text(action, exact=True).evaluate(
            """(button, path) => {
                document.querySelector('[data-testid=context-item-link]').href = path;
                button.click();
                return window.selection;
            }""",
            path,
        )
        assert result == [[expected], expected]
    assert panel.get_by_text("Track only").count() == 0
    menu = page.get_by_role("menu")
    for selector, action, track, expected in (
        ("#explicit", "Use track", "next", "track:selected"),
        ("#track", "Use track", "another", "track:selected"),
        ("#episode", "Use grouped track", "last", "episode:podcast"),
        ("#nested", "Use track", "final", "track:outer"),
    ):
        page.locator(selector).dispatch_event("contextmenu")
        if action == "Use grouped track":
            menu.locator("summary").click()
            assert menu.get_by_text("Track only").count() == 0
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
        assert result == [["spotify:" + expected], "spotify:track:" + track]
        assert menu.get_by_role("button").count() == 0
        assert panel.get_by_text("Track only").count() == 1
    page.locator("[data-testid=context-item-link]").evaluate(
        "link => link.removeAttribute('data-testid')"
    )
    for kind in ("episode", "track"):
        uri = f"spotify:{kind}:current"
        assert panel.get_by_text("Use track", exact=True).evaluate(
            """(button, kind) => {
                document.querySelector('[data-testid=now-playing-widget] a').href = '/' + kind + '/current';
                button.click();
                return window.selection;
            }""",
            kind,
        ) == [[uri], uri]


def playback_actions(page):
    assert (
        page.evaluate("""() => {
        const link = document.querySelector('[data-testid=now-playing-widget] a');
        const calls = [];
        for (const id of ["remove", "unload"]) {
            const dispose = AquaTune.register({id, setup({ui, on}) {
                const button = ui.button({label:id, onClick:() => calls.push(id)});
                on("track", () => id === "remove" ? button.remove() : dispose());
            }});
            const button = [...document.querySelectorAll(".sf-action")].find(b => b.textContent === id);
            link.href = "/track/" + id;
            button.click();
            dispose();
        }
        return calls;
    }""")
        == []
    )
    page.evaluate("""() => {
        document.querySelector("main").insertAdjacentHTML("beforeend",
            '<span data-testid="playback-position">0:35</span><span data-testid="playback-duration">3:00</span>');
    }""")
    page.add_script_tag(content=resource("starter.js").replace("__PLUGIN_ID__", "rewind"))
    rewind = page.locator("#aquatune-panel").get_by_text("−10 s", exact=True)
    attempts = rewind.evaluate("""button => {
        const notices = document.querySelector(".sf-notices");
        const duration = document.querySelector("[data-testid=playback-duration]");
        const bar = document.createElement("div");
        bar.dataset.testid = "playback-progressbar";
        bar.innerHTML = '<input type="range" max="180" value="35">';
        const attempts = [], events = [];
        for (const name of ["input","change"]) bar.firstChild.addEventListener(name, () => events.push(name));
        function press() {
            notices.replaceChildren();
            const before = bar.firstChild.value;
            button.click();
            attempts.push([before, bar.firstChild.value, notices.textContent, events.splice(0)]);
        }
        press();
        duration.after(bar);
        duration.textContent = "0:00";
        press();
        duration.textContent = "3:00";
        bar.firstChild.disabled = true;
        press();
        bar.firstChild.disabled = false;
        const position = document.querySelector("[data-testid=playback-position]");
        position.remove();
        bar.firstChild.removeAttribute("value");
        press();
        duration.before(position);
        position.textContent = "–:–";
        bar.firstChild.setAttribute("max", "bad");
        press();
        bar.firstChild.setAttribute("max", "180");
        bar.firstChild.setAttribute("value", "35");
        bar.firstChild.value = "35";
        position.remove();
        press();
        bar.firstChild.value = "35";
        duration.before(position);
        position.textContent = "0:35";
        press();
        return attempts;
    }""")
    for before, value, message, events in attempts[:-2]:
        assert value == before and events == []
        assert "Control unavailable" in message and "25 s" not in message
    assert attempts[-2:] == [["35", "25", "Playing · 25 s", ["input", "change"]]] * 2
    assert page.evaluate("""() => {
        const {Menu, Player} = Spicetify;
        const notices = document.querySelector(".sf-notices");
        const repeat = document.querySelector("[data-testid=control-button-repeat]");
        repeat.disabled = true;
        const widget = document.querySelector("[data-testid=now-playing-widget]");
        const volume = document.createElement("div");
        volume.dataset.testid = "volume-bar";
        volume.innerHTML = '<input type="range" value="50" max="100" disabled>';
        widget.append(volume);
        const calls = [];
        for (const id of ["playpause", "skip-forward", "skip-back", "shuffle", "mute", "like"]) {
            const target = document.createElement("button");
            target.dataset.testid = id === "mute" ? "volume-bar-toggle-mute-button" :
                id === "like" ? "add-button" : "control-button-" + id;
            target.setAttribute("aria-disabled", "true");
            target.onclick = () => calls.push(id);
            widget.append(target);
        }
        for (const action of [Player.togglePlay, Player.next, Player.previous, Player.toggleMute,
                Player.toggleHeart, Player.toggleShuffle, Player.toggleRepeat, () => Player.setVolume(.4),
                Player.increaseVolume, Player.decreaseVolume]) {
            notices.replaceChildren();
            const item = new Menu.Item("Try", false, action).register();
            item.element.click();
            item.deregister();
            if (!notices.textContent.includes("Control unavailable")) calls.push("missing warning");
        }
        const input = volume.firstChild;
        const previous = input.value;
        input.disabled = false;
        input.min = "20";
        input.value = "60";
        const decrease = new Menu.Item("Volume down", false, Player.decreaseVolume).register();
        decrease.element.click();
        decrease.deregister();
        return [calls, previous, input.value];
    }""") == [[], "50", "56"]


def exercise(browser):
    web_host_actions(browser)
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
        searches = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        cors = {"Access-Control-Allow-Origin": "*"}
        raw = f"https://raw.githubusercontent.com/example/widgets/{SHA}/"
        palettes = f"https://raw.githubusercontent.com/example/palettes/{SHA}/"
        manifest = [
            {"name": "First", "main": "a.js"},
            {"name": "Widgets", "main": "b.js", "branch": "café"},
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
                if "delayed" in url:
                    searches.append(route)
                    return
                repo = "example/palettes" if "spicetify-themes" in url else "example/widgets"
                item = {"full_name": repo, "stargazers_count": 3}
                return route.fulfill(json={"items": [item]}, headers=cors)
            if url in (
                "https://api.github.com/repos/example/widgets/commits?per_page=1&sha=HEAD",
                "https://api.github.com/repos/example/widgets/commits?per_page=1&sha=caf%C3%A9",
                "https://api.github.com/repos/example/palettes/commits?per_page=1&sha=caf%C3%A9",
                "https://api.github.com/repos/example/palettes/commits?per_page=1&sha=HEAD",
            ):
                return route.fulfill(json=[{"sha": SHA}], headers=cors)
            if url in (raw + "manifest.json", palettes + "manifest.json"):
                return route.fulfill(json=manifest, headers=cors)
            if url == raw + "a.js":
                pending.append(route)
                return
            if url in (raw + "b.js", palettes + "b.js"):
                return route.fulfill(body=WIDGETS, headers=cors)
            if url in (raw + "color.ini", palettes + "color.ini"):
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
        for key in ("ocean", "paper"):
            assert page.evaluate(
                """async id => {
                const request = AquaTuneCatalog.request;
                const rejected = await request("theme", {id,scheme:""}).then(() => false, () => true);
                const {theme,scheme} = await request("profile",{});
                return [rejected,theme,scheme];
            }""",
                key,
            ) == [True, "ocean", "2024"]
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
        playback_actions(page)
        page.evaluate("""() => {
            history.replaceState({music:"previous"}, "", "/index.html?previous");
            history.pushState({music:"current"}, "", "/index.html");
        }""")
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
            page.wait_for_function("!history.state?.aquatuneMarketplace")
            assert page.locator("main iframe").count() == 0
            assert page.get_by_text("Library", exact=True).is_visible()
        page.locator("#aquatune-marketplace").click()
        page.locator("#aquatune-marketplace").click()
        page.wait_for_function("!history.state?.aquatuneMarketplace")
        page.locator("#aquatune-marketplace").click()
        page.frame_locator("main iframe").locator("#query").press("Escape")
        page.wait_for_function("!history.state?.aquatuneMarketplace")
        page.evaluate("""() => {
            AquaTune.register({id:"history", setup({ui}) {
                ui.page({label:"Notes",render(root){root.textContent="Notes page"}}).open();
            }});
        }""")
        page.get_by_role("button", name="← Back").click()
        page.wait_for_function("!history.state?.aquatuneMarketplace")
        page.evaluate("history.back()")
        page.wait_for_function("history.state?.music === 'previous'")
        page.evaluate("history.forward()")
        page.wait_for_function("history.state?.music === 'current'")
        page.locator("#aquatune-marketplace").click()
        home.evaluate("""button => button.addEventListener("click", () => {
            history.pushState({music:"home"}, "", "/index.html?home");
        }, {once:true})""")
        home.click()
        page.wait_for_function("!document.querySelector('main iframe')")
        assert page.evaluate("history.state.music") == "home"
        page.evaluate("history.back()")
        page.locator("main iframe").wait_for()
        frame = page.frame_locator("main iframe")
        download = frame.locator("article button")
        dialog = frame.get_by_role("dialog")
        query = frame.locator("#query")
        query.fill("./clock")
        with page.expect_request("**/search/repositories?*clock*"):
            query.press("Enter")
        frame.get_by_text("Search results", exact=True).wait_for()
        assert not dialog.is_visible()
        query.fill("delayed")
        with page.expect_request("**/search/repositories?*delayed*"):
            query.press("Enter")
        query.fill("example/widgets")
        query.press("Enter")
        dialog.get_by_text("First").wait_for()
        frame.locator("#close").click()
        searches.pop().fulfill(
            json={
                "items": [
                    {"full_name": f"example/page-one-{i}", "stargazers_count": i} for i in range(20)
                ]
            },
            headers=cors,
        )
        with page.expect_request("**/search/repositories?*delayed*page=2*"):
            frame.locator("#next").click()
        searches.pop().fulfill(
            json={"items": [{"full_name": "example/widgets", "stargazers_count": 3}]}, headers=cors
        )
        frame.locator("article").get_by_role("heading", name="Widgets").wait_for()
        assert frame.locator("#page").inner_text() == "Page 2"
        query.fill("")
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
        page.evaluate("""() => {
            const key = "aquatune.catalog.v1", data = JSON.parse(localStorage.getItem(key));
            const [id] = Object.keys(data.items);
            data.items[crypto.randomUUID()] = data.items[id];
            delete data.items[id];
            localStorage.setItem(key, JSON.stringify(data));
        }""")
        responses = {raw + "manifest.json": encode(manifest), raw + "b.js": WIDGETS.encode()}
        with patch.object(market, "download", side_effect=responses.__getitem__):
            shared = market.remote("example/widgets", "Widgets", ref=SHA)
        other_source = market.collect(
            manifest[1] | {"kind": "extension"}, "other/widgets", SHA, lambda _: WIDGETS.encode()
        )
        other_source.save(store, enable=True)
        apply()
        page.reload()
        assert page.evaluate("window.runs") == 2
        shared.save(store, enable=True, replace=True)
        apply()
        page.reload()
        assert page.evaluate("[runs, Spicetify.Config.extensions]") == [1, ["Widgets"]]
        page.on("dialog", lambda dialog: dialog.accept())
        for scope, action, runs in (
            ("Shared profile", "Disable", 1),
            ("Local to Spotify", "Disable", 0),
            ("Shared profile", "Enable", 1),
            ("Local to Spotify", "Remove", 1),
        ):
            frame.locator("[data-tab=library]").click()
            copy = frame.locator('#packages .row:has(b:text-is("Widgets"))').filter(has_text=scope)
            assert SHA in copy.inner_text()
            copy.get_by_role("button", name=action).click()
            page.reload()
            assert page.evaluate("window.runs || 0") == runs
        frame.locator("[data-kind=extension]").click()
        download.click()
        dialog.locator(".row").filter(has_text="First").wait_for()
        frame.locator("#close").click()
        query.fill("example/widgets")
        query.press("Enter")
        dialog.get_by_text("First").wait_for()
        frame.locator("#close").click()
        frame.locator("[data-kind=theme]").click()
        dialog.get_by_role("button", name="Continue browsing").click()
        frame.locator("article").get_by_role("heading", name="Palettes").wait_for()
        assert query.input_value() == "example/widgets"
        query.fill("")
        download.click()
        dialog.get_by_role("heading", name="Remote").wait_for()
        dialog.get_by_text("example/palettes · theme").wait_for()
        with page.expect_navigation():
            dialog.get_by_role("button", name="Install & restart").click()
        assert colors() == ["#aabbcc", "#ffffff", "12,34,56"]
        manifest[2]["name"] = "Widgets"
        assert page.evaluate(
            """async revision => {
            const request = AquaTuneCatalog.request;
            for (const [repo,kind] of [["example/widgets","theme"], ["example/palettes","extension"]]) {
                const {ticket} = await request("inspect",{repo,kind,revision,name:"Widgets"});
                await request("install",{ticket});
            }
            const {items} = await request("profile",{});
            return Object.values(items).filter(i => i.name === "Widgets").map(i => [i.source,i.kind]).sort();
        }""",
            SHA,
        ) == [
            ["example/palettes", "extension"],
            ["example/widgets", "extension"],
            ["example/widgets", "theme"],
        ]
        assert page.evaluate("""async () => {
            const request = AquaTuneCatalog.request;
            const load = async code => {
                const file = new File([code], "same.js");
                const pkg = await request("inspect", {file});
                await request("install", {ticket:pkg.ticket});
                return pkg;
            };
            const first = await load("const apostrophe = s => /'/.test(s); import('https://example.org/module.js')");
            const second = await load("const name = 'distinct'");
            if (!first.notes.some(n => n.includes("additional code"))) return false;
            try { await load("const name = 'distinct'"); }
            catch (error) { return error.message === "Already installed" && first.files.main !== second.files.main; }
            return false;
        }""")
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

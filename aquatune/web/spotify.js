// SPDX-License-Identifier: GPL-3.0-only
// The independently implemented bridge is the sole host for AquaTune extensions.
(() => {
  const dock = document.createElement("div");
  dock.id = "aquatune-dock";
  const catalog = document.createElement("button");
  catalog.id = "aquatune-marketplace";
  catalog.textContent = "Marketplace";
  catalog.title = "AquaTune Marketplace";
// Mount only in the client's content area. Keep transport, title bar and library live.
  let page, host, frame;
  const region = () => [".Root__main-view", '[data-testid="main-view-container"]', '[data-testid="main-view"]', '[role="main"]', "main"]
    .map(selector => document.querySelector(selector)).find(el => el?.clientHeight > 120);
  const marker = "aquatuneMarketplace";
  function leave() {
    if (!page) return;
    host?.classList.remove("aquatune-view","aquatune-static");
    page.remove();
    page = host = frame = null;
    catalog.setAttribute("aria-pressed", "false");
    if (history.state?.[marker]) {
      const state = {...history.state};
      delete state[marker];
      history.replaceState(state, "", location.href);
    }
  }
  function open(tab = "store", viaHistory = false) {
    if (page?.isConnected) {
      frame.contentWindow?.postMessage({type:"aquatune-tab",tab}, location.origin);
      return;
    }
    host = region();
    if (!host) {
      catalog.title = "Open Spotify Home and try again";
      return;
    }
    catalog.title = "AquaTune Marketplace";
    if (!viaHistory && !history.state?.[marker]) {
      history.pushState({...history.state,[marker]:true}, "", location.href);
    }
    page = document.createElement("section");
    page.id = "aquatune-store";
    page.setAttribute("aria-label", "AquaTune Marketplace");
    frame = document.createElement("iframe");
    frame.title = "AquaTune Marketplace";
    frame.referrerPolicy = "no-referrer";
    frame.dataset.tab = tab;
    frame.srcdoc = window.AquaTunePage;
    page.append(frame);
    host.classList.toggle("aquatune-static", getComputedStyle(host).position === "static");
    host.classList.add("aquatune-view");
    host.append(page);
    catalog.setAttribute("aria-pressed","true");
  }
  window.addEventListener("popstate", e => e.state?.[marker] ? open("store", true) : leave());
  document.addEventListener("click", e => {
    if (!page || dock.contains(e.target) || page.contains(e.target)) return;
    if (e.target.closest('a[href^="/"], [data-testid="home-button"], [data-testid="global-nav-bar-home-button"], [data-testid="search-input"], input[role="searchbox"], button[aria-label="Home"], button[aria-label="Главная"]')) leave();
  }, true);
  window.addEventListener("message", e => {
    if (frame && e.source === frame.contentWindow && e.origin === location.origin && e.data?.type === "aquatune-leave") leave();
  });
  catalog.onclick = () => page?.isConnected ? leave() : open();
  catalog.setAttribute("aria-pressed","false");
  dock.append(catalog);
  document.body.append(dock);
  const homeCandidates = [
    '[data-testid="home-button"]', '[data-testid="home-link"]', '[data-testid="global-nav-bar-home-button"]',
    'a[href="/"]', 'button[aria-label="Home"]', 'button[aria-label="Главная"]',
    'button[aria-label="Početna"]', 'button[aria-label="Почетна"]'
  ].join(",");
  function place() {
    if (page && (!page.isConnected || !history.state?.[marker])) leave();
    const match = [...document.querySelectorAll(homeCandidates)].find(el => {
      const box = el.getBoundingClientRect();
      return box.width > 0 && box.top >= 0 && box.top < 75;
    });
    const home = match?.getBoundingClientRect();
    const search = document.querySelector('[data-testid="search-input"], input[role="searchbox"]')?.getBoundingClientRect();
    // Keep the back/forward buttons and the draggable title bar clear.
    const rightEdge = home?.left ?? (search && search.top < 75 ? search.left - 67 : innerWidth / 2 - 215);
    const top = Math.max(4, (home ? home.top + home.height / 2 : 32) - 18);
    const space = rightEdge - 150;
    dock.dataset.size = space > 238 ? "wide" : space > 166 ? "medium" : "small";
    const left = rightEdge - dock.offsetWidth - 8;
    dock.style.left = (left < 8 && home ? home.right + 8 : Math.max(8,left)) + "px";
    dock.style.top = top + "px";
  }
  requestAnimationFrame(place);
  window.addEventListener("resize", place);
  setInterval(place, 1500);
  const find = s => document.querySelector(s);
  const control = name => find('[data-testid="' + name + '"]');
  const seconds = el => (el?.textContent || "0").split(":")
    .reduce((sum, n) => sum * 60 + (parseInt(n, 10) || 0), 0);
  const play = () => control("control-button-playpause");
  const seek = () => find('[data-testid="playback-progressbar"] input, [data-testid="progress-bar"] input');
  const volume = () => find('[data-testid="volume-bar"] input, [data-testid="volume-bar-slider"] input');
  const shuffle = () => control("control-button-shuffle");
  const repeat = () => control("control-button-repeat");
  const heart = () => find('[data-testid="now-playing-widget"] [data-testid="add-button"], [data-testid="now-playing-widget"] [aria-checked]');
  const active = el => ["aria-pressed", "aria-checked"].some(k => el?.getAttribute(k) === "true");
  function read() {
    const track = control("context-item-link") || find('[data-testid="now-playing-widget"] a[href*="/track/"]');
    const id = track?.pathname?.match(/\/(track|episode)\/(\w+)/);
    const media = navigator.mediaSession;
    const metadata = media?.metadata;
    const button = play();
    return {
      title: track?.textContent || metadata?.title || "",
      artist: control("context-item-info-artist")?.textContent || metadata?.artist || "",
      album: metadata?.album || "",
      uri: id ? "spotify:" + id[1] + ":" + id[2] : "",
      art: metadata?.artwork?.[0]?.src || "",
      playing: media?.playbackState === "playing" || button?.getAttribute("data-paused") === "false"
        || /^(pause|пауза)/i.test(button?.ariaLabel || ""),
      duration: 1000 * seconds(control("playback-duration")),
      position: 1000 * seconds(control("playback-position")),
      volume: Number(volume()?.value ?? 0) / (Number(volume()?.max) || 1),
      saved: active(heart()), shuffle: active(shuffle()),
      repeat: active(repeat()) ? (/one|track/i.test(repeat()?.ariaLabel || "") ? "track" : "context") : "off"
    };
  }
  function slide(input, fraction) {
    if (!input || !Number.isFinite(fraction)) return;
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    set.call(input, (Number(input.max) || 1) * Math.min(1, Math.max(0, fraction)));
    for (const type of ["input", "change"]) input.dispatchEvent(new Event(type, {bubbles: true}));
  }
  function send(action, value) {
    const state = read();
    if (action === "seek-to") return slide(seek(), value * 1000 / state.duration);
    if (action === "volume") return slide(volume(), value / 100);
    if (action === "volume-up") return slide(volume(), state.volume + 0.05);
    if (action === "volume-down") return slide(volume(), state.volume - 0.05);
    if (action === "play-uri") {
      if (/^spotify:(track|episode|playlist|album|artist|show):[a-zA-Z0-9]+$/.test(value)) location.href = value;
      return;
    }
    if (action === "play" && state.playing || action === "pause" && !state.playing) return;
    if (action === "shuffle" && value === (state.shuffle ? "on" : "off")) return;
    if (action === "repeat" && value === state.repeat) return;
    const target = {play: play(), pause: play(), "play-pause": play(),
      next: control("control-button-skip-forward"), previous: control("control-button-skip-back"),
      mute: control("volume-bar-toggle-mute-button"), like: heart(), shuffle: shuffle(), repeat: repeat()}[action];
    if (target) target.click();
    else window.Spicetify.showNotification("Control unavailable: " + action, true);
  }
  const menu = document.createElement("details");
  menu.id = "aquatune-panel";
  const heading = document.createElement("summary");
  heading.textContent = "AquaTune";
  heading.title = "AquaTune";
  menu.append(heading);
  for (const [name,tab] of [["Extensions", "library"], ["Themes", "themes"]]) {
    const link = document.createElement("button");
    link.className = "sf-action";
    link.textContent = name;
    link.onclick = () => { menu.open = false; open(tab); };
    menu.append(link);
  }
  dock.append(menu);
  document.addEventListener("pointerdown", e => { if (!dock.contains(e.target)) menu.open = false; });
  document.addEventListener("keydown", e => { if (e.key === "Escape") menu.open = false; });
  const update = window.AquaTuneBridge({send, root: menu, storage: localStorage, initial: read()});
  window.AquaTuneBrowser(window.AquaTuneProfile.version);
  setInterval(() => update(read()), 400);
  window.AquaTuneCatalog.activate();
  if (history.state?.[marker]) requestAnimationFrame(() => open("store", true));
})();

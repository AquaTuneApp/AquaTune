// SPDX-License-Identifier: GPL-3.0-only
// The independently implemented bridge is the sole host for AquaTune extensions.
(() => {
  const dock = document.createElement("div");
  dock.id = "aquatune-dock";
  const catalog = document.createElement("button");
  catalog.id = "aquatune-marketplace";
  catalog.textContent = "Marketplace";
  catalog.title = "AquaTune Marketplace";
  // Marketplace and plugin pages share the same in-client navigation.
  let page, host, frame, activePage, unmount;
  const extensions = new Map();
  const region = () => [".Root__main-view", '[data-testid="main-view-container"]', '[data-testid="main-view"]', '[role="main"]', "main"]
    .map(selector => document.querySelector(selector)).find(el => el?.clientHeight > 120);
  const marker = "aquatuneMarketplace";
  function leave(back = true) {
    if (!page) return;
    const state = history.state;
    if (back && state?.[marker] === activePage) {
      setTimeout(() => { if (!page && history.state === state) history.back(); }, 0);
    }
    host?.classList.remove("aquatune-view","aquatune-static");
    const cleanup = unmount;
    page.remove();
    page = host = frame = activePage = unmount = null;
    catalog.setAttribute("aria-pressed", "false");
    if (typeof cleanup === "function") {
      try { cleanup(); } catch (error) { window.Spicetify.showNotification(error.message, true); }
    }
  }
  function open(tab = "store", viaHistory = false, key = true) {
    if (page?.isConnected && activePage === key) {
      frame?.contentWindow?.postMessage({type:"aquatune-tab",tab}, location.origin);
      return;
    }
    leave(false);
    const entry = extensions.get(key);
    if (key !== true && !entry) return;
    host = region();
    if (!host) {
      catalog.title = "Open Spotify Home and try again";
      return;
    }
    catalog.title = "AquaTune Marketplace";
    if (!viaHistory && history.state?.[marker] !== key) {
      const method = history.state?.[marker] ? "replaceState" : "pushState";
      history[method]({...history.state,[marker]:key}, "", location.href);
    }
    activePage = key;
    page = document.createElement("section");
    page.id = entry ? "aquatune-extension-page" : "aquatune-store";
    page.setAttribute("aria-label", entry?.label || "AquaTune Marketplace");
    host.classList.toggle("aquatune-static", getComputedStyle(host).position === "static");
    host.classList.add("aquatune-view");
    host.append(page);
    if (entry) {
      const back = document.createElement("button");
      back.textContent = "← Back";
      back.onclick = () => leave();
      const content = document.createElement("div");
      page.append(back, content);
      try { unmount = entry.render(content); }
      catch (error) { leave(); window.Spicetify.showNotification(error.message, true); }
    } else {
      frame = document.createElement("iframe");
      frame.title = "AquaTune Marketplace";
      frame.referrerPolicy = "no-referrer";
      frame.dataset.tab = tab;
      frame.srcdoc = window.AquaTunePage;
      page.append(frame);
      catalog.setAttribute("aria-pressed","true");
    }
  }
  const pages = {
    add(id, label, render) {
      const key = JSON.stringify([id, label]);
      if (extensions.has(key)) throw Error("Page already registered: " + label);
      const entry = {label, render};
      extensions.set(key, entry);
      const close = () => { if (activePage === key && extensions.get(key) === entry) leave(); };
      return {
        open() { if (extensions.get(key) === entry) { menu.open = false; open("store", false, key); } },
        close,
        remove() { close(); extensions.delete(key); }
      };
    }
  };
  const homeCandidates = [
    '[data-testid="home-button"]', '[data-testid="home-link"]', '[data-testid="global-nav-bar-home-button"]',
    'a[href="/"]', 'button[aria-label="Home"]', 'button[aria-label="Главная"]',
    'button[aria-label="Početna"]', 'button[aria-label="Почетна"]'
  ].join(",");
  window.addEventListener("popstate", e => e.state?.[marker] ? open("store", true, e.state[marker]) : leave(false));
  document.addEventListener("click", e => {
    if (!page || dock.contains(e.target) || page.contains(e.target)) return;
    if (e.target.closest(homeCandidates + ',a[href^="/"], [data-testid="search-input"], input[role="searchbox"]')) leave();
  }, true);
  window.addEventListener("message", e => {
    if (frame && e.source === frame.contentWindow && e.origin === location.origin && e.data?.type === "aquatune-leave") leave();
  });
  catalog.onclick = () => frame?.isConnected ? leave() : open();
  catalog.setAttribute("aria-pressed","false");
  dock.append(catalog);
  document.body.append(dock);
  function place() {
    syncControls();
    if (page && (!page.isConnected || !history.state?.[marker])) leave(false);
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
    fit();
  }
  // Keep the open menu inside the window and clear of the playback bar.
  function fit() {
    if (!menu.open) return;
    const box = menu.getBoundingClientRect();
    const bar = control("now-playing-bar")?.getBoundingClientRect();
    const top = box.bottom + 8;
    const bottom = bar && bar.top > top + 160 ? bar.top : innerHeight;
    list.style.top = top + "px";
    list.style.maxHeight = Math.max(80, bottom - top - 8) + "px";
    list.style.left = Math.max(8, Math.min(box.left, innerWidth - list.offsetWidth - 8)) + "px";
  }
  requestAnimationFrame(place);
  window.addEventListener("resize", place);
  setInterval(place, 1500);
  const find = s => document.querySelector(s);
  const control = name => find('[data-testid="' + name + '"]');
  function timeMs(el) {
    const text = el?.textContent?.trim();
    if (!text || !/^\d+(?::[0-5]\d){0,2}$/.test(text)) return null;
    return 1000 * text.split(":").reduce((value, part) => value * 60 + Number(part), 0);
  }
  const play = () => control("control-button-playpause");
  const seek = () => find('[data-testid="playback-progressbar"] input, [data-testid="progress-bar"] input');
  function volume() {
    const input = find('[data-testid="volume-bar"] input, [data-testid="volume-bar-slider"] input');
    // Browsers round a range to its step. Spotify's 10% step would hide or undo finer levels.
    const step = (Number(input?.max || 100) - Number(input?.min || 0)) / 100;
    if (input && step > 0 && !(Number(input.step || 1) <= step)) input.step = String(step);
    return input;
  }
  const shuffle = () => control("control-button-shuffle");
  const repeat = () => control("control-button-repeat");
  const heart = () => find('[data-testid="now-playing-widget"] [data-testid="add-button"], [data-testid="now-playing-widget"] [aria-checked]');
  const controls = new Map();
  function mount(slot, button) {
    controls.set(button, slot);
    syncControls();
    return () => controls.delete(button);
  }
  // Expose stable extension landmarks when Spotify uses generated CSS class names.
  function landmark(name, node) {
    const current = find("." + name);
    if (current) return current;
    if (node && node !== document.body) node.classList.add(name);
    return node;
  }
  function syncControls() {
    const bar = landmark("Root__now-playing-bar", control("now-playing-bar"));
    const widget = landmark("main-nowPlayingWidget-nowPlaying", control("now-playing-widget"));
    const left = widget?.parentElement;
    if (left && left !== bar && !left.contains(play())) landmark("main-nowPlayingBar-left", left);
    const like = heart();
    if (like && like.parentElement !== widget) landmark("main-nowPlayingWidget-actionButtonWrapper", like.parentElement);
    const lyrics = control("lyrics-button") || control("pip-toggle-button") || control("queue-button");
    const extra = lyrics?.parentElement;
    if (extra && extra !== bar) landmark("main-nowPlayingBar-extraControls", extra);
    const main = find("main");
    const container = control("main-view-container") || control("main-view");
    const parent = main?.parentElement;
    const parentIsContent = parent && parent.id !== "main" && !parent.contains(bar) &&
      !parent.querySelector("nav, aside") && parent.clientHeight > 120 &&
      Math.abs(parent.clientWidth - main.clientWidth) < 24;
    const view = landmark("Root__main-view", container || (parentIsContent ? parent : main));
    landmark("main-view-container", container || view);
    landmark("main-view-container__scroll-node-child", main);
    const root = find("#main");
    if (root && view && root.contains(view)) {
      let common = view.parentElement;
      while (bar && common && common !== root && !common.contains(bar)) common = common.parentElement;
      if (common && root.contains(common)) {
        landmark("Root", common);
        landmark("Root__top-container", common);
      }
    }
    landmark("Root__right-sidebar", control("right-sidebar"));
    for (const [button, slot] of controls) {
      const top = slot.startsWith("top-");
      const before = slot === "playbar" ? lyrics : slot === "widget" ? like :
        top && dock.dataset.size === "wide" ? (slot === "top-left" ? catalog : menu) : null;
      const target = before?.parentElement || (slot === "widget" && widget) || list;
      if (button.parentElement !== target) target.insertBefore(button, before || null);
      button.classList.toggle("aquatune-control", target !== list);
      button.classList.toggle("aquatune-fallback", target === list);
    }
  }
  const active = el => ["aria-pressed", "aria-checked"].some(k => el?.getAttribute(k) === "true");
  const available = el => el && !el.matches(":disabled, [aria-disabled=true]");
  function repeatMode() {
    const button = repeat();
    if (!button) return;
    const mode = button.dataset.repeatMode;
    if (["off","context","track"].includes(mode)) return mode;
    const label = button.ariaLabel || "";
    if (/^(enable repeat one|context)$/i.test(label)) return "context";
    if (/^(disable repeat|repeat one|track)$/i.test(label)) return "track";
    if (/^(enable repeat|off)$/i.test(label)) return "off";
    if (["aria-pressed","aria-checked"].some(k => button.getAttribute(k) === "false")) return "off";
  }
  async function setRepeat(mode) {
    let current = repeatMode();
    for (let count = 0; count < 2 && current && current !== mode; count++) {
      const button = repeat();
      if (!available(button)) break;
      button.click();
      if (repeatMode() === current) await new Promise(resolve => setTimeout(resolve, 400));
      const next = repeatMode();
      if (next === current) break;
      current = next;
    }
    if (current !== mode) window.Spicetify.showNotification("Repeat mode unavailable: " + mode, true);
  }
  function range(input) {
    if (!input || input.type !== "range" || !input.max.trim()) return null;
    const min = Number(input.min || 0), max = Number(input.max), value = input.valueAsNumber;
    if (![min, max, value].every(Number.isFinite) || min >= max || value < min || value > max) return null;
    return {min, max, fraction:(value - min) / (max - min)};
  }
  function read() {
    const track = control("context-item-link") ||
      find('[data-testid="now-playing-widget"] a:is([href*="/track/"], [href*="/episode/"])');
    const id = track?.pathname?.match(/\/(track|episode)\/(\w+)/);
    const media = navigator.mediaSession;
    const metadata = media?.metadata;
    const button = play();
    const duration = timeMs(control("playback-duration")) || 0;
    let position = timeMs(control("playback-position"));
    if (position === null || (duration && position > duration)) {
      const input = seek();
      const slider = range(input);
      // An uninitialized HTML range displays its midpoint, even with no player value.
      const raw = input?.getAttribute("value")?.trim();
      position = duration && slider && raw && Number.isFinite(Number(raw)) &&
        Number(raw) >= slider.min && Number(raw) <= slider.max ? Math.round(duration * slider.fraction) : null;
    }
    return {
      title: track?.textContent || metadata?.title || "",
      artist: control("context-item-info-artist")?.textContent || metadata?.artist || "",
      album: metadata?.album || "",
      uri: id ? "spotify:" + id[1] + ":" + id[2] : "",
      art: metadata?.artwork?.[0]?.src || "",
      playing: media?.playbackState === "playing" || button?.getAttribute("data-paused") === "false"
        || /^(pause|пауза)/i.test(button?.ariaLabel || ""),
      duration, position,
      volume: range(volume())?.fraction ?? 0,
      saved: active(heart()), shuffle: active(shuffle()),
      repeat: repeatMode()
    };
  }
  function slide(input, fraction, action) {
    const slider = range(input);
    if (!available(input) || !slider || !Number.isFinite(fraction)) throw Error("Control unavailable: " + action);
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    const step = input.getAttribute("step");
    // Deliver the exact value, then give the control its own step back.
    input.step = "any";
    try {
      set.call(input, slider.min + (slider.max - slider.min) * Math.min(1, Math.max(0, fraction)));
      for (const type of ["input", "change"]) input.dispatchEvent(new Event(type, {bubbles: true}));
    } finally {
      if (step === null) input.removeAttribute("step");
      else input.step = step;
    }
  }
  function send(action, value) {
    const state = read();
    if (action === "seek-to") return slide(seek(), state.position !== null && state.duration > 0 ? value * 1000 / state.duration : NaN, action);
    if (action === "volume") return slide(volume(), value / 100, action);
    if (action === "volume-up") return slide(volume(), state.volume + 0.05, action);
    if (action === "volume-down") return slide(volume(), state.volume - 0.05, action);
    if (action === "play-uri") {
      if (/^spotify:(track|episode|playlist|album|artist|show):[a-zA-Z0-9]+$/.test(value)) location.href = value;
      return;
    }
    if (action === "play" && state.playing || action === "pause" && !state.playing) return;
    if (action === "shuffle" && value === (state.shuffle ? "on" : "off")) return;
    if (action === "repeat" && value !== undefined) return setRepeat(value);
    const target = {play: play(), pause: play(), "play-pause": play(),
      next: control("control-button-skip-forward"), previous: control("control-button-skip-back"),
      mute: control("volume-bar-toggle-mute-button"), like: heart(), shuffle: shuffle(), repeat: repeat()}[action];
    if (!available(target)) throw Error("Control unavailable: " + action);
    target.click();
  }
  const menu = document.createElement("details");
  menu.id = "aquatune-panel";
  const heading = document.createElement("summary");
  heading.textContent = "AquaTune";
  heading.title = "AquaTune";
  const list = document.createElement("div");
  list.id = "aquatune-menu";
  menu.append(heading, list);
  menu.addEventListener("toggle", fit);
  const tabs = document.createElement("div");
  tabs.className = "aquatune-tabs";
  list.append(tabs);
  for (const [name,tab] of [["Extensions", "library"], ["Themes", "themes"]]) {
    const link = document.createElement("button");
    link.className = "sf-action";
    link.textContent = name;
    link.onclick = () => { menu.open = false; open(tab); };
    tabs.append(link);
  }
  dock.append(menu);
  document.addEventListener("pointerdown", e => { if (!dock.contains(e.target)) menu.open = false; });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || e.defaultPrevented || document.querySelector("dialog[open]")) return;
    if (menu.open) menu.open = false;
    else if (page) leave();
  });
  syncControls();
  // Buttons of one AquaTune plugin share a titled section.
  const groups = new Map();
  function group(id) {
    if (!groups.has(id)) {
      const section = document.createElement("section");
      const title = document.createElement("h4");
      title.textContent = (id[0].toUpperCase() + id.slice(1)).replace(/[-_.]+/g, " ");
      section.append(title);
      list.append(section);
      groups.set(id, section);
    }
    return groups.get(id);
  }
  const update = window.AquaTuneBridge({send, read, group, root:list, storage:localStorage, initial:read(),
    client:"spotify", mode:"web", pages, mount, overlayRoot:document.body});
  window.AquaTuneBrowser(window.AquaTuneProfile.version);
  setInterval(() => update(read()), 400);
  window.AquaTuneCatalog.activate();
  if (history.state?.[marker]) requestAnimationFrame(() => open("store", true, history.state[marker]));
})();

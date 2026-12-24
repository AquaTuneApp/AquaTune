// SPDX-License-Identifier: GPL-3.0-only
// Small, host-neutral surface for classic Spicetify extensions.
window.AquaTuneBridge = function ({send:control, read, dispatch, root, storage, initial = {}, config = {},
  client = "spotify", mode = "web", pages, mount, group, overlayRoot = root, onError}) {
  if (window.Spicetify || window.AquaTune) throw Error("Another customization runtime is active");
  let state = {};
  let sent = false;
  const send = (...args) => {
    sent = true;
    return control(...args);
  };
  const listeners = Object.create(null);
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    return node;
  };
  const notices = element("div");
  notices.className = "sf-notices";
  notices.setAttribute("role", "status");
  overlayRoot.append(notices);
  function showNotification(text, error = false, duration = 3500) {
    const line = element("div", String(text));
    if (error) line.style.color = "#ff8787";
    notices.append(line);
    setTimeout(() => line.remove(), Math.max(500, Math.min(30000, duration)));
  }
  function report(error) {
    const message = String(error?.message ?? error);
    onError?.(message);
    showNotification(message, true);
  }
  function emit(type, data) {
    const event = new Event(type);
    event.data = data;
    Player.dispatchEvent(event);
  }
  const seek = ms => send("seek-to", Math.max(0, Math.round(ms / 1000)));
  const repeat = ["off", "context", "track"];
  const Player = {
    eventListeners: listeners,
    addEventListener(type, fn) {
      const list = listeners[type] ||= [];
      if (!list.includes(fn)) list.push(fn);
    },
    removeEventListener(type, fn) {
      listeners[type] = (listeners[type] || []).filter(cb => cb !== fn);
    },
    dispatchEvent(event) {
      for (const fn of [...listeners[event.type] || []]) {
        try { fn.call(Player, event); } catch (e) { report(e); }
      }
    },
    isPlaying: () => !!state.playing,
    getProgress: () => state.position || 0,
    getDuration: () => state.duration || 0,
    getProgressPercent: () => state.duration ? state.position / state.duration : 0,
    getVolume: () => state.volume || 0,
    getMute: () => state.volume === 0,
    getShuffle: () => !!state.shuffle,
    getRepeat: () => repeat.includes(state.repeat) ? repeat.indexOf(state.repeat) : undefined,
    getHeart: () => !!state.saved,
    getNext: () => undefined,
    formatTime(ms) {
      const s = Math.floor(Math.max(0, ms) / 1000);
      return String(Math.floor(s / 60)).padStart(2,"0") + ":" + String(s % 60).padStart(2, "0");
    },
    play: () => send("play"),
    pause: () => send("pause"),
    togglePlay: () => send("play-pause"),
    next: () => send("next"),
    back: () => send("previous"),
    previous: () => send("previous"),
    playUri: async uri => send("play-uri", String(uri)),
    seek: n => seek(n >= 0 && n <= 1 ? n * state.duration : n),
    skipBack: (n = 15000) => seek(Player.getProgress() - n),
    skipForward: (n = 15000) => seek(Player.getProgress() + n),
    setVolume: n => send("volume", Math.max(0, Math.min(100, Math.round(n * 100)))),
    increaseVolume: () => send("volume-up"),
    decreaseVolume: () => send("volume-down"),
    toggleMute: () => send("mute"),
    setMute: muted => { if (!!muted !== Player.getMute()) send("mute"); },
    toggleHeart: () => send("like"),
    setHeart: liked => { if (!!liked !== Player.getHeart()) send("like"); },
    toggleRepeat: () => send("repeat"),
    setRepeat: n => send("repeat", repeat[n] || "off"),
    toggleShuffle: () => send("shuffle"),
    setShuffle: on => send("shuffle", on ? "on" : "off")
  };
  function update(next) {
    const old = state;
    state = next;
    sent = false;
    const {title, artist, album, duration, position, art, uri, playing, saved} = state;
    const metadata = {title, artist_name: artist, album_title: album, image_url: art,
      duration: String(duration || 0), "collection.in_collection": String(!!saved)};
    const item = title ? {name: title, uri: uri || "", duration: {milliseconds: duration},
      artists: [{name: artist}], album: {name: album}, metadata, isLocal: false} : null;
    Player.data = item ? {item, is_playing: !!playing, is_paused: !playing, position_as_of_timestamp: position,
      isPlaying: !!playing, isPaused: !playing, positionAsOfTimestamp: position,
      duration, timestamp: Date.now(), track: item,
      options: {shuffling_context: !!state.shuffle, ...(repeat.includes(state.repeat) && {
        repeating_track: state.repeat === "track", repeating_context: state.repeat === "context"})}} : null;
    Player.origin = Player.data;
    if (["title", "artist", "album", "uri"].some(k => state[k] !== old[k])) emit("songchange", Player.data);
    if (playing !== old.playing) emit("onplaypause", Player.data);
    if (position !== old.position) emit("onprogress", position);
    if (state.volume !== old.volume) emit("onvolumechange", state.volume);
    return sent;
  }

  function refresh() {
    if (!read || !update(read())) return true;
    showNotification("Playback changed. Choose an action again.", true);
    return false;
  }
  function invoke(item, action, explicit) {
    const handler = item.element.onclick;
    const run = () => {
      if (item.disabled || item.element.onclick !== handler) return;
      if (explicit ? !registeredContext(item) : item.element.isConnected === false) return;
      try { action(); } catch (error) { report(error); }
    };
    if (dispatch) return dispatch(run);
    if (refresh()) run();
  }
  class Item {
    constructor(name, active, click, icon) {
      this.element = element("button");
      this.element.className = "sf-action";
      this.name = name;
      this.icon = icon;
      this.isEnabled = active;
      this.onClick = click;
    }
    get onClick() { return this._onClick; }
    set onClick(fn) {
      this._onClick = fn;
      this.element.onclick = e => this.invoke(this, e);
    }
    invoke(...args) {
      invoke(this, () => this.onClick?.(...args));
    }
    set name(value) { this.element.textContent = value; this.element.title = value; }
    get name() { return this.element.textContent; }
    set label(v) { this.name = v; }
    get label() { return this.name; }
    set active(v) { this.isEnabled = v; }
    get active() { return this.isEnabled; }
    set tooltip(v) { this.name = v; }
    get tooltip() { return this.name; }
    set isEnabled(v) { this.element.setAttribute("aria-pressed", !!v); }
    get isEnabled() { return this.element.getAttribute("aria-pressed") === "true"; }
    set isActive(v) { this.isEnabled = v; }
    get isActive() { return this.isEnabled; }
    set disabled(v) { this.element.disabled = !!v; }
    get disabled() { return this.element.disabled; }
    setState(v) { this.isEnabled = v; }
    setName(v) { this.name = v; }
    setIcon(value) { this.icon = value; }
    register() { root.append(this.element); return this; }
    deregister() { this.element.remove(); }
  }
  class SubMenu {
    constructor(name, items = []) {
      this.element = element("details");
      this.title = element("summary", name);
      this.element.append(this.title);
      this.items = new Set();
      for (const entry of items) this.addItem(entry);
    }
    setName(name) { this.title.textContent = name; }
    addItem(item) { this.items.add(item); this.element.append(item.element); }
    removeItem(item) { this.items.delete(item); item.deregister(); }
    register() { root.append(this.element); return this; }
    deregister() { this.element.remove(); }
  }
// Tooltip instances on DOM controls can be updated by an extension after mounting.
  function Tippy(reference, props = {}) {
    if (typeof reference === "string") return Array.from(document.querySelectorAll(reference), el => Tippy(el, props));
    if (!reference?.addEventListener) return Array.from(reference || [], el => Tippy(el, props));
    reference._tippy?.destroy?.();
    const tip = element("div");
    tip.className = "at-tooltip";
    tip.setAttribute("role","tooltip");
    const state = {isEnabled:true, isVisible:false, isDestroyed:false};
    const instance = {
      reference, props:{...props}, popper:tip, state,
      setContent(content) {
        this.props.content = content;
        if (content instanceof Node) tip.replaceChildren(content);
        else tip.textContent = String(content ?? "");
      },
      setProps(next) {
        Object.assign(this.props, next);
        if ("content" in next) this.setContent(next.content);
      },
      show() {
        if (!state.isEnabled || state.isDestroyed || !reference.getBoundingClientRect) return;
        if (instance.props.onShow?.(instance) === false) return;
        const rect = reference.getBoundingClientRect();
        document.body.append(tip);
        Object.assign(tip.style,{position:"fixed",zIndex:"2147483000",pointerEvents:"none",
          background:"#28292c",color:"#fff",padding:"5px 9px",borderRadius:"5px",font:"13px system-ui",
          top:(rect.top > 50 ? rect.top-tip.offsetHeight-6 : rect.bottom+6)+"px",
          left:Math.max(4,Math.min(innerWidth-tip.offsetWidth-4,rect.left+(rect.width-tip.offsetWidth)/2))+"px"});
        state.isVisible = true;
        instance.props.onShown?.(instance);
      },
      hide() {
        if (state.isVisible) instance.props.onHide?.(instance);
        tip.remove();
        state.isVisible = false;
      },
      enable() { state.isEnabled = true; },
      disable() { state.isEnabled = false; instance.hide(); },
      destroy() {
        instance.hide();
        for (const [evt, callback] of events) reference.removeEventListener?.(evt,callback);
        state.isDestroyed = true;
        delete reference._tippy;
      }
    };
    const events = [["mouseenter", instance.show],["focus", instance.show],
      ["mouseleave", instance.hide], ["blur", instance.hide], ["click",instance.hide]];
    if (props.trigger !== "manual") for (const [evt, callback] of events) reference.addEventListener(evt,callback);
    reference._tippy = instance;
    instance.setContent(typeof props.content === "function" ? props.content(reference) : props.content);
    return instance;
  }
  Tippy.defaultProps = {placement:"top", delay:0};
  class Button extends Item {
    constructor(name, icon, click, disabled = false, active = false, register = true) {
      super(name, active, click, icon);
      this.disabled = disabled;
      this.tippy = Tippy(this.element, {content:name});
      if (register) this.register();
    }
    get slot() { return "playbar"; }
    get name() { return this.element.title; }
    set name(text) {
      this.element.title = text;
      this.element.setAttribute("aria-label", text);
      this.tippy?.setContent(text);
      this.paint();
    }
    get icon() { return this._icon; }
    set icon(value) { this._icon = value; this.paint(); }
    paint() {
      if (!mount) { this.element.textContent = this.name; return; }
      const icon = window.Spicetify?.SVGIcons[this.icon] || this.icon;
      const label = element("span", this.name);
      const glyph = element("span");
      glyph.setAttribute("aria-hidden", "true");
      glyph.textContent = this.name?.trim().slice(0, 1) || "♪";
      // Only accept geometric SVG primitives. Do not insert arbitrary extension text as HTML.
      if (typeof icon === "string" && icon.trim().startsWith("<")) {
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        const doc = new DOMParser().parseFromString("<svg>" + icon + "</svg>", "image/svg+xml");
        const box = doc.querySelector("svg svg")?.getAttribute("viewBox") || "0 0 16 16";
        svg.setAttribute("viewBox", box);
        for (const shape of doc.querySelectorAll("path,rect,circle,ellipse,line,polygon,polyline")) {
          const child = document.createElementNS(svg.namespaceURI, shape.localName);
          for (const {name,value} of shape.attributes) {
            if (/^(d|cx|cy|r|rx|ry|x|x1|x2|y|y1|y2|width|height|points|transform|fill-rule|clip-rule|stroke-width|stroke-linecap|stroke-linejoin)$/.test(name))
              child.setAttribute(name, value);
            if (name === "stroke" || name === "fill") child.setAttribute(name, value === "none" ? "none" : "currentColor");
          }
          svg.append(child);
        }
        if (svg.childElementCount) glyph.replaceChildren(svg);
      }
      this.element.replaceChildren(glyph, label);
    }
    register() {
      if (!mount) return super.register();
      if (!this.detach) this.detach = mount(this.slot, this.element);
      return this;
    }
    deregister() {
      this.detach?.();
      this.detach = null;
      this.tippy.hide();
      super.deregister();
    }
  }
  class Widget extends Button {
    get slot() { return "widget"; }
  }
  class TopButton extends Button {
    get slot() { return this.isRight ? "top-right" : "top-left"; }
    constructor(name, icon, click, disabled = false, isRight = false) {
      super(name, icon, click, disabled, false, false);
      this.isRight = isRight;
      this.register();
    }
  }

  const bindings = new Map();
  const normalize = key => {
    const s = typeof key === "string" ? key : [
      key.ctrl && "ctrl", key.alt && "alt", key.shift && "shift", key.meta && "meta", key.key
    ].filter(Boolean).join("+");
    return s.toLowerCase().replace(/\bmod\b/g, "ctrl").split("+").sort().join("+");
  };
  class Mousetrap {
    bind(keys, fn) {
      for (const key of [keys].flat()) bindings.set(normalize(key), fn);
      return this;
    }
    unbind(keys) { for (const key of [keys].flat()) bindings.delete(normalize(key)); }
    reset() { bindings.clear(); }
    static get bindings() { return new Map(bindings); }
    static bind(...args) { return keyboard.bind(...args); }
    static unbind(...args) { return keyboard.unbind(...args); }
  }
  const keyboard = new Mousetrap();
  const KEYS = {ESCAPE:"Escape", ENTER:"Enter", SPACE:"Space", BACKSPACE:"Backspace", TAB:"Tab",
    CAPS:"Capslock", DELETE:"Delete", HOME:"Home", END:"End", PAGEUP:"PageUp", PAGEDOWN:"PageDown",
    LEFT:"Left", RIGHT:"Right", UP:"Up", DOWN:"Down"};
  for (let i = 1; i <= 12; i++) KEYS["F" + i] = "F" + i;
  for (const key of "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") KEYS[key] = key.toLowerCase();
  function onKey(event) {
    if (event.target?.closest?.("input, textarea, [contenteditable=true]")) return;
    const keys = [event.ctrlKey && "ctrl", event.altKey && "alt", event.shiftKey && "shift",
      event.metaKey && "meta", event.key === " " ? "space" : event.key.replace(/^Arrow/, "")].filter(Boolean);
    const combo = normalize(keys.join("+"));
    const handler = bindings.get(combo);
    if (!handler) return;
    try {
      if (!refresh() || bindings.get(combo) !== handler || handler(event, combo) === false) event.preventDefault();
    } catch (error) { report(error); }
  }
  document.addEventListener("keydown", onKey);

  const modal = element("dialog");
  modal.className = "sf-dialog";
  // A closed <details> menu suppresses the layout of its descendants, even modal dialogs.
  overlayRoot.append(modal);
  const PopupModal = {
    display({title, content}) {
      modal.setAttribute("aria-label", title || "AquaTune");
      const close = element("button", "Close");
      close.onclick = () => modal.close();
      modal.replaceChildren(element("h3", title));
      if (typeof content === "string") {
        const body = element("div");
        body.innerHTML = content;
        modal.append(body);
      } else if (content instanceof Node) modal.append(content);
      modal.append(close);
      if (!modal.open) modal.showModal();
    },
    hide: () => modal.close()
  };
  function parseURI(value) {
    const match = String(value).match(/^(?:spotify:|https:\/\/open\.spotify\.com\/)(\w+)[:/]([a-zA-Z0-9]+)/);
    if (!match) return null;
    const [, type, id] = match;
    return {type, id, toURI: () => "spotify:" + type + ":" + id,
      toURL: () => "https://open.spotify.com/" + type + "/" + id,
      toString() { return this.toURI(); }};
  }
  const URI = {fromString: parseURI, from: parseURI, Type: {}};
  for (const kind of ["Track", "Album", "Artist", "Playlist", "Show", "Episode"]) {
    URI.Type[kind.toUpperCase()] = kind.toLowerCase();
    URI["is" + kind] = u => parseURI(u)?.type === kind.toLowerCase();
  }
  const context = new Set();
  let selection;
  const contextUris = explicit => explicit ?? (state.uri ? [state.uri] : []);
  class ContextItem extends Item {
    constructor(name, click, shouldAdd = () => true, icon, disabled = false) {
      super(name, false, click, icon);
      this.disabled = disabled;
      this.shouldAdd = shouldAdd;
    }
    invoke() {
      const explicit = selection?.uris;
      invoke(this, () => {
        const uris = contextUris(explicit);
        if (uris.length) this.onClick?.(uris, undefined, undefined);
      }, explicit);
    }
    register() { context.add(this); renderContext(); return this; }
    deregister() { context.delete(this); this.element.remove(); }
  }
  class ContextGroup extends SubMenu {
    constructor(name, items, shouldAdd = () => true) {
      super(name);
      this.items = new Set(items);
      this.shouldAdd = shouldAdd;
    }
    addItem(item) { this.items.add(item); renderContext(); }
    removeItem(item) { super.removeItem(item); renderContext(); }
    register() { context.add(this); renderContext(); return this; }
    deregister() { context.delete(this); this.element.remove(); }
  }
  function registeredContext(item, entries = context) {
    for (const entry of entries) {
      if (entry === item || (entry instanceof ContextGroup && registeredContext(item, entry.items))) return true;
    }
    return false;
  }
  function renderContext() {
    const uris = contextUris(selection?.uris);
    function render(item, target) {
      item.element.remove();
      try {
        if (!uris.length || item.shouldAdd?.(uris, undefined, undefined) === false) return;
        if (item instanceof ContextGroup) {
          let visible = false;
          for (const child of item.items) if (render(child, item.element)) visible = true;
          if (!visible) return;
        }
        target.append(item.element);
        return true;
      } catch (error) { report(error); }
    }
    for (const item of context) render(item, selection?.target ?? root);
  }
  Player.addEventListener("songchange", () => { if (!selection) renderContext(); });
  document.addEventListener("contextmenu", event => {
    const anchor = event.target?.closest?.("a[href], [data-uri]");
    const local = anchor?.origin === location.origin && anchor?.pathname?.match(/\/(track|episode)\/([a-zA-Z0-9]+)/);
    const uri = parseURI(anchor?.dataset.uri) ||
      parseURI(local ? "spotify:" + local[1] + ":" + local[2] : anchor?.href) ||
      parseURI(event.target?.closest?.("[data-uri]")?.dataset.uri);
    if (!uri || !context.size) return dismissContext();
    setTimeout(() => {
      selection = {uris:[uri.toURI()], target:document.querySelector('[role="menu"]') || root};
      renderContext();
    }, 0);
  });
  function dismissContext() {
    if (!selection) return;
    selection = undefined;
    renderContext();
  }
  document.addEventListener("click", e => {
    if (!selection?.target.contains(e.target?.closest?.("summary"))) dismissContext();
  });
  document.addEventListener("keydown", e => { if (e.key === "Escape") dismissContext(); });
  const LocalStorage = {get: k => storage.getItem(k), set: (k, v) => storage.setItem(k, v),
    remove: k => storage.removeItem(k)};
  window.Spicetify = {Tippy, TippyProps:{...Tippy.defaultProps}, Player, LocalStorage, showNotification, PopupModal, URI, Mousetrap,
    ContextMenu: {Item: ContextItem, SubMenu: ContextGroup},
    Locale: {getLocale: () => navigator.language, getRegion: () => navigator.language.split("-")[1] || ""},
    Keyboard: {KEYS, registerShortcut: (key, fn) => keyboard.bind(key, fn),
      registerImportantShortcut: (key, fn) => keyboard.bind(key, fn),
      deregisterShortcut: key => keyboard.unbind(key),
      _deregisterShortcut: key => keyboard.unbind(key),
      changeShortcut(key, next) {
        const fn = bindings.get(normalize(key));
        keyboard.unbind(key);
        if (fn) keyboard.bind(next, fn);
      }},
    Topbar: {Button: TopButton}, Playbar: {Button, Widget}, Menu: {Item, SubMenu},
    Platform: {PlaybackAPI: {
      getVolume: Player.getVolume, setVolume: Player.setVolume, getMute: Player.getMute,
      setMute: Player.setMute, addEventListener: (key, cb) =>
        Player.addEventListener(key === "volume" ? "onvolumechange" : key, cb),
      removeEventListener: (key, cb) =>
        Player.removeEventListener(key === "volume" ? "onvolumechange" : key, cb)
    }, PlayerAPI: {
      getState: () => Player.data, getVolume: Player.getVolume, setVolume: Player.setVolume,
      pause: Player.pause, resume: Player.play, skipToNext: Player.next, skipToPrevious: Player.back,
      seekTo: seek, addEventListener: Player.addEventListener, removeEventListener: Player.removeEventListener
    }},
    Config: config, SVGIcons: {
      clock: '<circle cx="8" cy="8" r="7" stroke="currentColor" fill="none"/><path d="M8 3v5l3 2" fill="none" stroke="currentColor"/>'
    }};
  window.AquaTune = window.AquaTuneSDK({client, mode, pages, group, Player, Item, storage, seek, report,
    state: read || (() => state), notify: showNotification});
  update(initial);
  return update;
};

// SPDX-License-Identifier: GPL-3.0-only
// Shared by the Spotify page, Spotifast's QuickJS engine and the optional web hosts.
window.AquaTuneSDK = function ({client, mode, pages, group, Player, Item, storage, seek, state, notify, report}) {
  const plugins = new Set();
  const events = new Map([
    ["track", "songchange"], ["playback", "onplaypause"],
    ["progress", "onprogress"], ["volume", "onvolumechange"]
  ]);
  const features = new Set(["player", "events", "settings", "ui.button", "notify"]);
  if (mode !== "native") features.add("dom");
  if (pages) features.add("ui.page");
  const repeatModes = ["off", "context", "track"];
  // These depend on what the connected player reports, not only on the host.
  function supports(feature) {
    const s = state();
    if (feature === "player.like") return typeof s.saved === "boolean";
    if (feature === "player.modes") return typeof s.shuffle === "boolean" && repeatModes.includes(s.repeat);
    return features.has(feature);
  }
  function snapshot() {
    const s = state();
    return {
      track: s.title ? {title:s.title, artist:s.artist || "", album:s.album || "", uri:s.uri || ""} : null,
      playing: !!s.playing, positionMs: s.position || 0, durationMs: s.duration || 0, volume: s.volume ?? 0,
      liked: s.title && typeof s.saved === "boolean" ? s.saved : null,
      shuffle: typeof s.shuffle === "boolean" ? s.shuffle : null,
      repeat: repeatModes.includes(s.repeat) ? s.repeat : null
    };
  }
  const player = Object.freeze({
    snapshot, play:Player.play, pause:Player.pause, toggle:Player.togglePlay,
    next:Player.next, previous:Player.previous,
    seek(ms) {
      if (!Number.isFinite(ms)) throw TypeError("Expected a position in milliseconds");
      const duration = state().duration;
      seek(duration > 0 ? Math.min(ms, duration) : ms);
    },
    setVolume(level) {
      if (!Number.isFinite(level)) throw TypeError("Expected volume between 0 and 1");
      Player.setVolume(level);
    },
    setLiked(liked) {
      if (!supports("player.like")) throw Error("player.like unavailable in this client");
      if (state().title && !!liked !== state().saved) Player.toggleHeart();
    },
    setShuffle(on) {
      if (!supports("player.modes")) throw Error("player.modes unavailable in this client");
      if (!!on !== state().shuffle) Player.setShuffle(!!on);
    },
    setRepeat(value) {
      if (!repeatModes.includes(value)) throw TypeError("Expected off, context or track");
      if (!supports("player.modes")) throw Error("player.modes unavailable in this client");
      if (value !== state().repeat) Player.setRepeat(repeatModes.indexOf(value));
    }
  });
  function settings(id) {
    const path = key => "aquatune.plugin." + id + ":" + key;
    return Object.freeze({
      get(key, fallback = null) {
        const raw = storage.getItem(path(key));
        if (raw === null) return fallback;
        try { return JSON.parse(raw); } catch { return fallback; }
      },
      set(key, value) {
        const json = JSON.stringify(value);
        if (json === undefined) throw TypeError("Expected a JSON value");
        storage.setItem(path(key), json);
      },
      remove: key => storage.removeItem(path(key))
    });
  }
  function register({id, setup}) {
    if (typeof id !== "string" || !/^[a-z0-9][a-z0-9._-]{0,79}$/.test(id) || typeof setup !== "function")
      throw TypeError("Expected a plugin ID and setup function");
    if (plugins.has(id)) throw Error("Already registered: " + id);
    plugins.add(id);
    let alive = true;
    const cleanup = new Set();
    function check() {
      if (!alive) throw Error("Plugin disposed: " + id);
    }
    function own(fn) {
      cleanup.add(fn);
      return () => { if (cleanup.delete(fn)) fn(); };
    }
    function dispose() {
      if (!alive) return;
      alive = false;
      for (const fn of [...cleanup].reverse()) {
        try { if (cleanup.delete(fn)) fn(); } catch (e) { report(id + ": " + e); }
      }
      plugins.delete(id);
    }
    function on(type, callback) {
      check();
      if (!events.has(type) || typeof callback !== "function") throw TypeError("Invalid player listener");
      const event = events.get(type);
      const listener = () => { if (alive) callback(snapshot()); };
      Player.addEventListener(event, listener);
      return own(() => Player.removeEventListener(event, listener));
    }
    function button({label, onClick}) {
      check();
      if (!label || typeof onClick !== "function") throw TypeError("Expected a label and click handler");
      const item = new Item(label, false, () => {
        try { onClick(snapshot()); } catch (e) { report(id + ": " + e); }
      }).register();
      group?.(id).append(item.element);
      return {
        get label() { return item.name; },
        set label(text) { item.name = String(text); },
        remove: own(() => item.deregister())
      };
    }
    function page({label, render}) {
      check();
      if (!pages) throw Error("ui.page unavailable in this client");
      if (!label || typeof render !== "function") throw TypeError("Expected a page label and renderer");
      const entry = pages.add(id, label, render);
      const removePage = own(entry.remove);
      const action = button({label, onClick:entry.open});
      return {open:entry.open, close:entry.close, remove() { action.remove(); removePage(); }};
    }
    const api = Object.freeze({client, mode, supports, player, on, notify, settings:settings(id),
      ui:Object.freeze({button, page})});
    try {
      const done = setup(api);
      if (typeof done === "function") own(done);
      else if (done !== undefined) throw TypeError("setup must return a cleanup function or nothing");
    } catch (error) {
      dispose();
      throw error;
    }
    return dispose;
  }
  return Object.freeze({apiVersion:1, client, mode, supports, register});
};

// SPDX-License-Identifier: GPL-3.0-only
// Full-page synced lyrics over the album colors. Lyrics come from the open LRCLIB database.
AquaTune.register({
  id: "aqua-lyrics",
  setup({player, supports, settings, ui, notify}) {
    if (!supports("ui.page") || !supports("dom")) {
      ui.button({label:"Lyrics", onClick:() => notify("Aqua Lyrics needs Spotify Desktop")});
      return;
    }
    const API = "https://lrclib.net/api/";
    const CSS = `
.aqua-lyrics { position:absolute; inset:0; overflow:hidden; color:#fff; background:#10181b; font-family:inherit; }
.aqua-lyrics-art { position:absolute; inset:-20%; background:center/cover no-repeat; opacity:0;
  filter:blur(70px) saturate(1.7) brightness(.5); transition:opacity 1.2s; animation:aqua-drift 50s ease-in-out infinite alternate; }
@keyframes aqua-drift { from { transform:rotate(-5deg) scale(1.1); } to { transform:rotate(7deg) scale(1.35); } }
.aqua-lyrics-scroll { position:absolute; inset:0; overflow-y:auto; scrollbar-width:none; padding:38vh clamp(24px,8%,120px) 45vh;
  box-sizing:border-box; -webkit-mask:linear-gradient(transparent 6%,#000 26%,#000 74%,transparent); }
.aqua-lyrics-scroll::-webkit-scrollbar { display:none; }
.aqua-lyrics-line { display:block; width:100%; margin:0; border:0; padding:.32em 0; background:none; color:inherit; text-align:start;
  font:800 clamp(24px,3.6vw,46px)/1.22 inherit; font-family:inherit; font-weight:800; font-size:clamp(24px,3.6vw,46px); line-height:1.22;
  white-space:pre-wrap; overflow-wrap:anywhere; opacity:.34; filter:blur(1.4px); transform:scale(.96); transform-origin:left center;
  transition:opacity .35s,filter .35s,transform .45s cubic-bezier(.2,.9,.3,1.2); }
.aqua-lyrics-line:dir(rtl) { transform-origin:right center; }
button.aqua-lyrics-line { cursor:pointer; }
.aqua-lyrics-line.near, .aqua-lyrics-line:hover, .aqua-lyrics-line:focus-visible { filter:none; opacity:.55; }
.aqua-lyrics-line.active { opacity:1; filter:none; transform:none; text-shadow:0 0 28px #ffffff40; }
.aqua-lyrics-line.plain { opacity:.9; filter:none; transform:none; font-size:clamp(18px,2.2vw,28px); }
.aqua-lyrics-line.active .word { color:transparent; text-shadow:none; -webkit-background-clip:text; background-clip:text;
  background-image:linear-gradient(90deg,#fff calc(var(--p,0)*1% - 6%),#ffffff61 calc(var(--p,0)*1% + 6%)); }
.aqua-lyrics-line.active:dir(rtl) .word { background-image:linear-gradient(270deg,#fff calc(var(--p,0)*1% - 6%),#ffffff61 calc(var(--p,0)*1% + 6%)); }
.aqua-lyrics-info { position:absolute; left:0; right:0; bottom:0; display:flex; align-items:center; gap:8px; padding:12px 24px;
  font-size:13px; }
.aqua-lyrics-info span { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; opacity:.75; }
.aqua-lyrics-info button { border:0; border-radius:14px; padding:6px 12px; background:#ffffff1f; color:inherit; cursor:pointer; font-size:12px; }
.aqua-lyrics-info button:hover { background:#ffffff38; }
.aqua-lyrics-info[data-synced=false] button { display:none; }
#aquatune-extension-page:has(.aqua-lyrics) > button { position:absolute; z-index:2; top:16px; left:24px; background:#0006; color:#fff; }
@media (prefers-reduced-motion:reduce) { .aqua-lyrics-art { animation:none; } .aqua-lyrics-line { transition:none; } }`;

    const cache = new Map();
    const node = (tag, name, text) => {
      const element = document.createElement(tag);
      if (name) element.className = name;
      if (text) element.textContent = text;
      return element;
    };
    const trackKey = track => track ? JSON.stringify([track.title, track.artist]) : "";

    function parseLrc(text) {
      const lines = [];
      for (const row of String(text || "").split(/\r?\n/)) {
        const stamps = [...row.matchAll(/\[(\d+):(\d{1,2}(?:\.\d+)?)\]/g)];
        const words = row.replace(/\[\d+:[\d.]+\]|<\d+:[\d.]+>/g, "").replace(/ {2,}/g, " ").trim();
        for (const [, minutes, seconds] of stamps)
          lines.push({start:Math.round((minutes * 60 + Number(seconds)) * 1000), text:words, words:[]});
      }
      return lines.sort((a, b) => a.start - b.start);
    }
    function scalar(raw) {
      if (raw.startsWith('"')) return JSON.parse(raw);
      if (raw.startsWith("'")) return raw.slice(1, -1).replace(/''/g, "'");
      if (/^[|>]/.test(raw)) throw Error("Unsupported text");
      return raw;
    }
    // LRCLIB's word timing is a small, regular YAML file. Anything unexpected falls back to the LRC lines.
    function parseWords(text) {
      const lines = [];
      let inside = false, line, item;
      for (const row of String(text || "").split(/\r?\n/)) {
        if (/^\S/.test(row) && !row.startsWith("-")) { inside = row.startsWith("lines:"); continue; }
        if (!inside) continue;
        const entry = row.match(/^(\s*)- text: ?(.*)$/);
        const time = row.match(/^\s*(start|end)_ms: (\d+)\s*$/);
        if (entry) {
          item = {text:scalar(entry[2]), start:NaN, end:NaN};
          if (line && entry[1].length > line.indent) line.words.push(item);
          else lines.push(line = Object.assign(item, {indent:entry[1].length, words:[]}));
        } else if (time && item) item[time[1]] = Number(time[2]);
      }
      if (!lines.length || !lines.every(l => Number.isFinite(l.start) &&
          l.words.every(w => Number.isFinite(w.start) && Number.isFinite(w.end)))) throw Error("Unsupported timing");
      return lines;
    }
    function convert(data) {
      if (!data) return null;
      if (data.instrumental) return {instrumental:true, synced:false, lines:[]};
      let lines = parseLrc(data.syncedLyrics);
      if (data.hasWordSync) { try { lines = parseWords(data.lyricsfile); } catch { /* keep the LRC lines */ } }
      if (lines.length) {
        if (lines[0].start > 4000) lines.unshift({start:0, text:"", words:[]});
        return {synced:true, lines};
      }
      const plain = String(data.plainLyrics || "").trim();
      return plain ? {synced:false, lines:plain.split(/\r?\n/).map(text => ({text, words:[]}))} : null;
    }
    async function request(path, query, signal) {
      const response = await fetch(API + path + "?" + new URLSearchParams(query),
        {signal, credentials:"omit", referrerPolicy:"no-referrer"});
      if (response.status === 404) return null;
      if (!response.ok) throw Error("LRCLIB returned " + response.status);
      return response.json();
    }
    async function load(track, duration, signal) {
      const key = trackKey(track);
      if (cache.has(key)) return cache.get(key);
      const seconds = Math.round(duration / 1000);
      const exact = await request("get", {track_name:track.title, artist_name:track.artist, duration:seconds}, signal);
      let result = convert(exact);
      if (!result?.synced && !result?.instrumental) {
        // "Song - 2011 Remaster" and "Song (feat. Someone)" are usually listed under the short title.
        const title = track.title.replace(/\s+[-–]\s+.*$/, "").replace(/\s*[([](feat|ft|with|remaster).*?[)\]]/i, "").trim() || track.title;
        const found = await request("search", {track_name:title, artist_name:track.artist}, signal);
        const close = (Array.isArray(found) ? found : [])
          .filter(item => item.syncedLyrics && Math.abs(item.duration - seconds) <= 3)
          .sort((a, b) => !!b.hasWordSync - !!a.hasWordSync || Math.abs(a.duration - seconds) - Math.abs(b.duration - seconds));
        result = convert(close[0]) || result;
      }
      cache.set(key, result);
      if (cache.size > 30) cache.delete(cache.keys().next().value);
      return result;
    }

    function render(root) {
      const style = node("style");
      style.textContent = CSS;
      const stage = node("div", "aqua-lyrics");
      const art = node("div", "aqua-lyrics-art");
      const scroll = node("div", "aqua-lyrics-scroll");
      const info = node("div", "aqua-lyrics-info");
      const credit = node("span");
      const earlier = node("button", "", "Lyrics earlier"), later = node("button", "", "Lyrics later");
      info.append(credit, earlier, later);
      stage.append(art, scroll, info);
      root.append(style, stage);

      let offset = Number(settings.get("offset", 0)) || 0;
      let current = null, lyrics = null, rows = [], active = -1, request = null, frame = 0;
      let polled = 0, state = player.snapshot(), touched = 0, coverUrl = "";
      const clock = {base:0, at:performance.now(), shown:-1, playing:false};

      function shift(ms) {
        offset = Math.max(-5000, Math.min(5000, offset + ms));
        settings.set("offset", offset);
        notify("Lyrics offset " + (offset > 0 ? "+" : "") + offset / 1000 + " s");
      }
      earlier.onclick = () => shift(100);
      later.onclick = () => shift(-100);
      for (const type of ["wheel", "touchmove"]) scroll.addEventListener(type, () => { touched = performance.now(); }, {passive:true});

      // The player shows whole seconds. Follow its ticks and fill in the time between them.
      function sync(now) {
        const shown = state.positionMs;
        const guess = clock.base + (clock.playing ? now - clock.at : 0);
        if (shown !== clock.shown || state.playing !== clock.playing) {
          const ticked = shown !== clock.shown && shown % 1000 === 0;
          const drift = shown - guess;
          clock.base = ticked && Math.abs(drift) < 250 ? guess + drift * 0.3 :
            ticked || Math.abs(drift) > 1000 ? shown : guess;
          clock.at = now;
          clock.shown = shown;
          clock.playing = state.playing;
        }
      }
      const position = now => clock.base + (clock.playing ? Math.min(now - clock.at, 1500) : 0) + offset;

      function cover() {
        const image = document.querySelector('[data-testid="now-playing-widget"] img');
        const works = navigator.mediaSession?.metadata?.artwork;
        const url = works?.[works.length - 1]?.src || image?.src || "";
        if (url === coverUrl) return;
        coverUrl = url;
        art.style.backgroundImage = url ? "url(" + JSON.stringify(url) + ")" : "";
        art.style.opacity = url ? 1 : 0;
      }
      function message(text) {
        lyrics = null;
        rows = [];
        active = -1;
        info.dataset.synced = "false";
        scroll.replaceChildren(node("div", "aqua-lyrics-line plain", text));
      }
      function show(result) {
        lyrics = result;
        active = -1;
        info.dataset.synced = String(result.synced);
        rows = result.lines.map(line => {
          const row = node(result.synced ? "button" : "div", "aqua-lyrics-line" + (result.synced ? "" : " plain"));
          row.dir = "auto";
          if (line.words.length) row.append(...line.words.map(word => node("span", "word", word.text)));
          else row.textContent = line.text || (result.synced ? "♪" : "\u00a0");
          if (result.synced) row.onclick = () => { touched = 0; player.seek(Math.max(0, line.start - offset)); };
          return row;
        });
        scroll.replaceChildren(...rows);
        scroll.scrollTop = 0;
      }
      async function change(track) {
        request?.abort();
        const mine = request = new AbortController();
        credit.textContent = track ? track.title + " · " + track.artist : "";
        touched = 0;
        if (!track) return message("Play something to see its lyrics");
        message("Looking for lyrics…");
        try {
          const result = await load(track, state.durationMs, mine.signal);
          if (mine.signal.aborted) return;
          if (!result) return message("No lyrics found for this track");
          if (result.instrumental) return message("♪ Instrumental");
          show(result);
          credit.textContent += " · Lyrics from LRCLIB";
        } catch {
          if (!mine.signal.aborted) message("Could not load lyrics. Check your connection.");
        }
      }
      function highlight(now) {
        if (!lyrics?.synced) return;
        const time = position(now);
        let index = -1;
        while (index + 1 < lyrics.lines.length && lyrics.lines[index + 1].start <= time) index++;
        if (index !== active) {
          active = index;
          rows.forEach((row, i) => {
            row.classList.toggle("active", i === index);
            row.classList.toggle("near", i !== index && Math.abs(i - index) < 2);
          });
          const row = rows[Math.max(0, index)];
          if (now - touched > 4000 || !touched) scroll.scrollTo({
            top: row.offsetTop - (scroll.clientHeight - row.offsetHeight) * 0.42,
            behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"
          });
        }
        lyrics.lines[index]?.words.forEach((word, i) => {
          const part = Math.max(0, Math.min(1, (time - word.start) / Math.max(1, word.end - word.start)));
          // The soft edge is 6% wide on both sides, so run past both ends.
          rows[index].children[i].style.setProperty("--p", (part * 112 - 6).toFixed(1));
        });
      }
      function draw(now) {
        frame = requestAnimationFrame(draw);
        if (now - polled > 100) {
          polled = now;
          state = player.snapshot();
          const key = trackKey(state.track);
          // The title changes before the length does, so wait until both are there.
          if (key !== current && (!state.track || state.durationMs > 0)) {
            current = key;
            change(state.track);
          }
          cover();
        }
        sync(now);
        highlight(now);
      }
      frame = requestAnimationFrame(draw);
      return () => {
        cancelAnimationFrame(frame);
        request?.abort();
      };
    }
    // Spotify's own lyrics button is in the playback bar, so put this one right beside it.
    const icon = '<svg viewBox="0 0 16 16"><path d="M1 2.5h9V4H1zM1 6.5h6V8H1zM1 10.5h5V12H1z"/>' +
      '<path d="M12 5.5l1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1z"/></svg>';
    let opened = false, bar;
    const page = ui.page({
      label: "Lyrics",
      render(root) {
        const close = render(root);
        opened = true;
        if (bar) bar.active = true;
        return () => {
          opened = false;
          if (bar) bar.active = false;
          close();
        };
      }
    });
    const Playbar = window.Spicetify?.Playbar;
    if (Playbar?.Button) bar = new Playbar.Button("Aqua Lyrics", icon, () => opened ? page.close() : page.open());
    return () => bar?.deregister();
  }
});

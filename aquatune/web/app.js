// SPDX-License-Identifier: GPL-3.0-only
"use strict";
const $ = selector => document.querySelector(selector);
const $$ = selector => document.querySelectorAll(selector);
const iconPaths = {
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  box: "M3 8h18v12H3z M2 4h20v4H2z M10 12h4",
  palette: "M20 14c-2 2-6-1-6 2s3 5-2 5a9 9 0 1 1 8-7 M7 12v.4 M9 8v.4 M14 7v.4 M17 10v.4",
  wave: "M3 10v4 M8 5v14 M13 2v20 M18 7v10 M22 10v4",
  upload: "M12 16V3 M6 9l6-6 6 6 M4 15v5h16v-5",
  search: "M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0 M16 16l5 5",
  back: "M18 5 7 12l11 7z M5 5v14", next: "M6 5l11 7-11 7z M19 5v14",
  play: "M7 4v16l13-8z", pause: "M7 5h3v14H7z M15 5h3v14h-3z"
};
function icon(el, name) {
  const solid = ["play","pause","back","next"].includes(name);
  el.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="' +
    (solid ? "currentColor" : "none") + '"><path d="' + iconPaths[name] + '"/></svg>';
}
for (const el of $$("[data-icon]")) icon(el, el.dataset.icon);

const embedded = window !== window.parent && !!window.parent.AquaTuneCatalog;
if (embedded) {
  document.body.classList.add("embedded");
  $('[data-tab="snippets"]').hidden = false;
  const nav = $("nav");
  const bar = document.createElement("div");
  bar.className = "tabs";
  bar.append($(".switch"), nav);
  $("header").after(bar);
  $("header").prepend($(".brand svg"));
  $("aside").hidden = true;
  $('[data-tab="store"]').hidden = true;
  $('[data-tab="themes"]').textContent = "Color schemes";
  $("header small").textContent = "AquaTune";
  const frameHost = window.parent.document.documentElement;
  for (const key of ["main","card","text","subtext","button"]) {
    const color = getComputedStyle(frameHost).getPropertyValue("--spice-" + key);
    if (color) document.documentElement.style.setProperty("--host-" + key, color);
  }
  window.addEventListener("message", event => {
    if (event.source !== parent || event.origin !== window.origin || event.data?.type !== "aquatune-tab") return;
    if (["store","library","themes"].includes(event.data.tab)) tab(event.data.tab);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !$("#details").open)
      parent.postMessage({type:"aquatune-leave"}, window.origin);
  });
}
let token = location.hash.slice(1);
try { token ||= sessionStorage.getItem("sfToken"); } catch {}
if (token && !embedded) {
  try { sessionStorage.setItem("sfToken", token); } catch {}
  history.replaceState(null, "", location.pathname + location.search);
}
async function api(method, data = {}) {
  if (embedded) return window.parent.AquaTuneCatalog.request(method,data);
  const result = await fetch("/api/" + method, {method:"POST", body:JSON.stringify(data),
    headers:{"X-AquaTune":token || "", "Content-Type":"application/json"}});
  const body = await result.json();
  if (!result.ok) throw Error(body.error);
  return body;
}
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
let timeout;
function notify(message) {
  clearTimeout(timeout);
  $("#toast").textContent = message;
  $("#toast").hidden = false;
  timeout = setTimeout(() => $("#toast").hidden = true, 5000);
}
function button(label, onClick, cls) {
  const b = node("button", label, cls);
  b.onclick = async () => {
    b.disabled = true;
    try { await onClick(); }
    catch (e) { failure(e); }
    finally { b.disabled = false; }
  };
  return b;
}
const modal = $("#details");
const content = $("#content");
function failure(e) {
  if (modal.open) content.append(node("p", e.message, "error"));
  else notify(e.message);
}
$("#close").onclick = () => modal.close();
const headings = {snippets:["Snippets","Custom CSS"],store:["Marketplace","Spicetify catalog"], library:["Installed","Your collection"],
  themes:["Themes","Appearance"], live:["Live panel","Spotifast extensions"]};
function tab(name,scroll = true) {
  for (const key of Object.keys(headings)) $("#" + key).hidden = key !== name;
  for (const el of $$("[data-tab]")) el.classList.toggle("chosen", el.dataset.tab === name);
  [$("#title").textContent, $("#eyebrow").textContent] = headings[name];
  if (embedded) {
    $("#title").textContent = "Marketplace";
    $("#eyebrow").textContent = "AquaTune";
    for (const el of $$("[data-kind]")) el.classList.toggle("chosen", name === "store" && el.dataset.kind === kind);
  }
  if (scroll) window.scrollTo(0, 0);
}
for (const el of $$("[data-tab]")) el.onclick = () => tab(el.dataset.tab);

let profile, state = {}, kind = "extension", page = 1, generation = 0;
const frames = new Map();
async function refresh() {
  profile = await api("profile");
  if (embedded && $("#snippets").hidden) $("#css-input").value = profile.css || "";
  $("#version").textContent = "v" + profile.version;
  $("#count").textContent = Object.keys(profile.items).length;
  $("#packages").replaceChildren();
  const pending = Object.entries(profile.downloads || {});
  if (pending.length) $("#packages").append(node("h3","Downloads"));
  for (const [ticket,item] of pending) {
    const row = node("div",null,"row");
    const info = node("div");
    info.append(node("b",item.name),node("p","Downloaded · " + item.source));
    row.append(info,button("Install", () => promptInstall({...item,ticket})),
      button("Discard",async () => { await api("discard",{ticket}); await refresh(); }));
    $("#packages").append(row);
  }
  if (pending.length) $("#packages").append(node("h3","Installed"));
  for (const [id, item] of Object.entries(profile.items)) {
    const row = node("div", null, "row");
    const info = node("div");
    info.append(node("b", item.name), node("p", item.kind + " · " + item.source));
    for (const note of item.notes) info.append(node("p", note));
    row.append(info);
    if (item.kind === "extension") {
      row.append(button(item.enabled ? "Disable" : "Enable", async () => {
        if (!item.enabled && !confirm("Trust " + item.name + "? It can control playback and will run inside Spotify after Apply. Only enable code you trust.")) return;
        await api(item.enabled ? "disable" : "enable", {id});
        await refresh();
      }, item.enabled ? "active" : ""));
    } else row.append(button("Choose scheme", () => tab("themes")));
    row.append(button("Remove", async () => {
      if (!confirm("Remove " + item.name + " from the profile?")) return;
      await api("remove", {id});
      await refresh();
    }));
    $("#packages").append(row);
  }
  if (!pending.length && !Object.keys(profile.items).length) $("#packages").append(node("p","Install from Marketplace or import a local JavaScript file.", "empty"));
  drawThemes();
  if (!embedded) syncFrames();
}
async function saveCSS(value) {
  try {
    await api("css", {css:value});
    $("#css-input").value = value;
    notify(value ? "Applied to Spotify" : "Custom styles cleared");
  } catch (error) { failure(error); }
}
$("#css-save").onclick = () => saveCSS($("#css-input").value);
$("#css-clear").onclick = () => saveCSS("");
function drawThemes() {
  $("#palettes").replaceChildren();
  const builtins = Object.entries(profile.builtins).map(([id, colors]) => [id, {name:id, colors}]);
  const custom = Object.entries(profile.items).filter(([,item]) => item.kind === "theme");
  for (const [id, item] of [...builtins, ...custom]) {
    const tile = node("div", null, "tile");
    let select;
    if (item.colors) {
      const preview = node("div", null, "preview");
      for (const index of [3, 2, 5, 7, 8, 0]) {
        const swatch = node("span");
        swatch.style.background = "#" + item.colors[index];
        preview.append(swatch);
      }
      tile.append(preview);
    }
    tile.append(node("h3",item.name));
    if (item.schemes) {
      select = node("select");
      for (const s of item.schemes) select.append(new Option(s, s));
      if (profile.theme === id && profile.scheme) select.value = profile.scheme;
      select.setAttribute("aria-label",item.name + " scheme");
      tile.append(select);
    }
    const active = profile.theme === id;
    const choose = button(active ? "Selected" : "Select", async () => {
      await api("theme", {id, scheme:select?.value});
      await refresh();
      notify("Theme selected. Apply it to your client below.");
    }, active ? "active" : "");
    if (select) select.onchange = () => choose.textContent = "Select";
    tile.append(choose);
    $("#palettes").append(tile);
  }
}
for (const el of $$("[data-apply],[data-restore]")) el.onclick = async () => {
  const client = el.dataset.apply || el.dataset.restore;
  const action = el.dataset.apply ? "apply" : "restore";
  if (embedded) {
    if (confirm("Reload Spotify now? Playback may pause.")) await api("apply");
    return;
  }
  const warning = client === "spotify" && action === "apply"
    ? "This installs CSS and all enabled scripts inside Spotify. Use only trusted packages." : "Changes the client's local files.";
  if (!confirm("Quit " + client + " first. " + warning + " Continue?")) return;
  try {
    await api(action, {client});
    notify(client + (action === "apply" ? " updated" : " restored") + ". Reopen the client.");
  } catch (e) { failure(e); }
};

async function inspect(input) {
  content.replaceChildren(node("h2", "Downloading…"));
  if (!modal.open) modal.showModal();
  const item = await api("inspect", input);
  await refresh();
  if (modal.open) promptInstall(item);
  else notify("Saved to Installed → Downloads");
}
function promptInstall(item) {
  if (!modal.open) modal.showModal();
  content.replaceChildren(node("small","Download complete"),node("h2",item.name),node("p",item.source + " · " + item.kind));
  if (item.revision) content.append(node("code", "Revision " + item.revision));
  for (const [key, hash] of Object.entries(item.files)) content.append(node("code", key + " · SHA-256 " + hash));
  for (const note of item.notes) content.append(node("p", note));
  if (item.schemes) content.append(node("p", item.schemes.join(" · ")));
  if (item.kind === "extension") content.append(node("p","Installing enables JavaScript from this author. Only continue if you trust the source.","error"));
  content.append(node("p",embedded ? "Install now and restart Spotify’s interface? Playback may pause." :
    "Install and reload the extension panel? The players will keep playing."));
  const actions = node("div",null,"actions");
  actions.append(button(embedded ? "Install & restart" : "Install & reload", async () => {
    await api("install",{ticket:item.ticket,activate:true});
    if (embedded) await api("apply",{client:"spotify"});
    else location.reload();
  },"primary"),button("Continue browsing",() => {
    modal.close();
    tab("store",false);
    notify("Saved to Installed → Downloads");
  }));
  content.append(actions);
}
async function listing(repo) {
  content.replaceChildren(node("h2", repo), node("p","Reading manifest…"));
  modal.showModal();
  const {revision,entries} = await api("listing", {repo});
  if (entries.length === 1 && Object.values(profile.items).some(i =>
    i.name === entries[0].name && i.source.toLowerCase() === repo.toLowerCase())) {
    modal.close();
    tab("library");
    return;
  }
  if (entries.length === 1) return inspect({repo,revision,name:entries[0].name});
  const a = node("a", "View repository ↗");
  a.href = "https://github.com/" + repo + "/tree/" + revision;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  content.replaceChildren(node("h2",repo),a);
  for (const entry of entries) {
    const row = node("div", null, "row");
    const info = node("div");
    info.append(node("b",entry.name), node("p",entry.description));
    row.append(info,button("Download", () => inspect({repo, revision, name:entry.name}),"download"));
    content.append(row);
  }
}
$("#import").onclick = () => $("#file").click();
$("#file").onchange = async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  if (file.size > 4 * 1024 * 1024) return notify("Choose a .js file under 4 MiB");
  try { await inspect({name:file.name,code:await file.text()}); } catch (err) { failure(err); }
};

// Original record-sleeve illustrations, generated locally for each repository.
function cover(repo, index) {
  const palette = [["#453879","#bcabff"],["#8e3927","#ffa16d"],["#104e4b","#7ae8c8"],
    ["#6f254e","#ffa0cf"],["#293d68","#8bbcff"],["#545c21","#d9ee85"]];
  const [bg, ink] = palette[index % palette.length];
  const svg = document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 340 112");
  svg.setAttribute("preserveAspectRatio","xMidYMid slice");
  svg.setAttribute("aria-hidden","true");
  const seed = Array.from(repo).reduce((a,c) => a + c.charCodeAt(0), 0);
  let lines = '<rect width="340" height="112" fill="' + bg + '"/>';
  for (let n=0; n<29; n++) {
    const x = 80 + seed%185;
    const shift = 14 * Math.sin(n/6);
    if (index % 3 === 0) lines += '<ellipse cx="' + (x+shift+n*2) + '" cy="54" rx="' + (9+n*4) + '" ry="' + (4+n*2.2) + '" transform="rotate(' + (n*4+seed%40) + ' ' + x + ' 54)"/>';
    else if (index % 3 === 1) lines += '<path d="M-5 ' + (105-n*3) + ' Q ' + (x-94) + ' ' + (n*8-95) + ' ' + x + ' 54 T350 ' + (n*5) + '"/>';
    else lines += '<circle cx="' + (x+shift-n*3) + '" cy="' + (53+shift) + '" r="' + (4+n*3.9) + '"/>';
  }
  svg.innerHTML = '<g fill="none" stroke="' + ink + '" stroke-width="1.6">' + lines + '</g>';
  return svg;
}
async function search() {
  const query = $("#query").value.trim().replace(/^https:\/\/github.com\//, "").replace(/\/$/, "");
  if (/^[\w.-]+\/[\w.-]+$/.test(query)) return listing(query).catch(failure);
  const current = ++generation;
  $("#cards").replaceChildren();
  $("#results").textContent = "Finding repositories…";
  $(".pager").hidden = true;
  try {
    const items = await api("search", {query,kind,page});
    if (current !== generation) return;
    $("#results").textContent = !items.length ? "No repositories found" : query ? "Search results" : "Popular " + kind + "s";
    let index = 0;
    for (const {repo,description,stars} of items) {
      if (["spicetify/cli","spicetify/marketplace"].includes(repo)) continue;
      const [owner,slug] = repo.split("/");
      const card = node("article",null,"tile");
      const heading = node("h3",slug.replace(/[-_]+/g," ").replace(/(^| )\w/g,c => c.toUpperCase()));
      heading.title = slug;
      const actions = node("div");
      const existing = Object.values(profile.items).find(i => i.source.toLowerCase() === repo.toLowerCase() &&
        i.name.toLowerCase().replace(/ +/g,"-") === slug.toLowerCase());
      const action = existing ? button("Installed", () => tab("library"), "active") :
        button("↓ Download", () => listing(repo),"download");
      actions.append(node("span","★ " + stars.toLocaleString()), action);
      card.append(cover(repo, index++),heading,node("small",owner),node("p",description || repo),actions);
      $("#cards").append(card);
    }
    $(".pager").hidden = items.length < 20 && page === 1;
    $("#prev").disabled = page === 1;
    $("#next").disabled = items.length < 20 || page === 50;
    $("#page").textContent = "Page " + page;
  } catch (e) {
    $("#results").textContent = "Catalog unavailable";
    $("#cards").append(node("p",e.message,"empty"));
  }
}
$("#search").onsubmit = event => { event.preventDefault(); page = 1; search(); };
$("#prev").onclick = () => { page--; search(); tab("store"); };
$("#next").onclick = () => { page++; search(); tab("store"); };
for (const el of $$("[data-kind]")) el.onclick = () => {
  kind = el.dataset.kind;
  tab("store");
  for (const b of $$("[data-kind]")) b.classList.toggle("chosen", el === b);
  page = 1; search();
};

function syncFrames() {
  const list = $("#frames");
  list.querySelector(".empty")?.remove();
  for (const [source, entry] of frames) {
    const item = profile.active.find(item => item.id === entry.id);
    if (!item || item.code !== entry.code) {
      entry.box.remove();
      frames.delete(source);
    }
  }
  for (const item of profile.active) {
    if ([...frames.values()].some(f => f.id === item.id)) continue;
    const box = node("div",null,"extension");
    const title = node("b",profile.items[item.id].name);
    const error = node("p",null,"error");
    const bindings = node("p");
    const iframe = node("iframe");
    iframe.title = title.textContent;
    iframe.setAttribute("sandbox","allow-scripts");
    iframe.src = "/frame.html";
    box.append(title,bindings,error,iframe);
    list.append(box);
    frames.set(iframe.contentWindow,{...item, box, iframe, error, bindings, sent:false, times:[]});
  }
  if (!frames.size) list.append(node("p",profile.native ? "Extensions are running in Spotifast. Open Marketplace → Installed there for controls." : "Enable an extension in Installed to start it here.","empty"));
}
window.addEventListener("message", async event => {
  const entry = frames.get(event.source);
  if (!entry || event.origin !== "null" || !event.data) return;
  const msg = event.data;
  try {
    if (msg.type === "ready" && !entry.sent) {
      entry.sent = true;
      event.source.postMessage({type:"init", code:entry.code, memory:entry.memory, state, theme:profile.theme},"*");
    } else if (msg.type === "resize") entry.iframe.height = Math.min(620,Math.max(65,Number(msg.height) || 0));
    else if (msg.type === "dialog") entry.iframe.height = msg.open ? 480 : 100;
    else if (msg.type === "bindings" && Array.isArray(msg.keys)) {
      entry.bindings.textContent = "Shortcuts · " + msg.keys.slice(0,30).join("  ").slice(0,180);
    }
    else if (msg.type === "failure") entry.error.textContent = String(msg.message).slice(0,500);
    else if (["control","memory"].includes(msg.type)) {
      const now = Date.now();
      entry.times = entry.times.filter(t => now-t < 1000);
      if (entry.times.length >= 20) throw Error("Too many extension requests");
      entry.times.push(now);
      if (msg.type === "memory") await api("memory", {id:entry.id,values:msg.values});
      else await api("control", {action:msg.action,value:msg.value});
    }
  } catch (e) { entry.error.textContent = e.message; }
});
// Only forward shortcuts while the user is on Live panel, outside text inputs.
document.addEventListener("keydown", e => {
  if ($("#live").hidden || modal.open || e.target.closest("input,select,textarea,[contenteditable]")) return;
  for (const [source,entry] of frames) if (entry.bindings.textContent) {
    source.postMessage({type:"shortcut", key:e.key, code:e.code, keyCode:e.keyCode,
      shiftKey:e.shiftKey,ctrlKey:e.ctrlKey,altKey:e.altKey,metaKey:e.metaKey}, "*");
  }
});
async function poll() {
  try { state = await api("state"); } catch { state = {connected:false}; }
  $("#connection").classList.toggle("on",!!state.connected);
  $("#connection").textContent = state.connected ? "Spotifast" : "Offline";
  $("#track").textContent = state.title || (state.connected ? "Nothing playing" : "Open Spotifast");
  $("#artist").textContent = state.artist || "";
  for (const el of $$("[data-control]")) el.disabled = !state.connected;
  $("#progress").value = state.duration ? state.position / state.duration : 0;
  icon($('[data-control="play-pause"] i'),state.playing ? "pause" : "play");
  for (const [source, entry] of frames) if (entry.sent) source.postMessage({type:"state",state},"*");
}
for (const el of $$("[data-control]")) el.onclick = async () => {
  try { await api("control",{action:el.dataset.control}); await poll(); } catch (e) { failure(e); }
};
async function start() {
  if (!embedded) await poll();
  await refresh();
  const target = window.frameElement?.dataset?.tab;
  if (embedded && ["store","library","themes"].includes(target)) tab(target);
  if (!embedded || !$("#store").hidden) search();
  if (embedded) {
    $("#library > p").textContent = "Spotify uses the shared profile and packages saved in this client. Reload Spotify to apply changes.";
    for (const el of $$("[data-apply=spotify]")) el.textContent = "Reload Spotify";
    return;
  }
  async function tick() {
    await poll();
    setTimeout(tick,state.connected ? 900 : 3500);
  }
  setTimeout(tick,1000);
}
start().catch(failure);

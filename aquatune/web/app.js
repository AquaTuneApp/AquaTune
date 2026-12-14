// SPDX-License-Identifier: GPL-3.0-only
"use strict";
const $ = selector => document.querySelector(selector);
const $$ = selector => document.querySelectorAll(selector);
const iconPaths = {
  upload: "M12 16V3 M6 9l6-6 6 6 M4 15v5h16v-5",
  search: "M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0 M16 16l5 5",
};
function icon(el, name) {
  el.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="' + iconPaths[name] + '"/></svg>';
}
for (const el of $$("[data-icon]")) icon(el, el.dataset.icon);

{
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
const api = (method, data = {}) => window.parent.AquaTuneCatalog.request(method,data);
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
let dialogGeneration = 0;
function dismiss() {
  dialogGeneration++;
  modal.close();
}
$("#close").onclick = dismiss;
modal.oncancel = dismiss;
function tab(name,scroll = true) {
  if (modal.open) dismiss();
  for (const key of ["store","library","themes","snippets"]) $("#" + key).hidden = key !== name;
  for (const el of $$("[data-tab]")) el.classList.toggle("chosen", el.dataset.tab === name);
  for (const el of $$("[data-kind]")) el.classList.toggle("chosen", name === "store" && el.dataset.kind === kind);
  if (scroll) window.scrollTo(0, 0);
  if (name === "store" && results?.kind !== kind) search();
}
for (const el of $$("[data-tab]")) el.onclick = () => tab(el.dataset.tab);

let profile, kind = "extension", results;
function packageDetails(id, item) {
  const scope = id.startsWith("local:") ? "Local to Spotify" : "Shared profile";
  const version = item.revision ? "Revision " + item.revision :
    Object.entries(item.files || {}).map(([part, hash]) => part + " SHA-256 " + hash).join(" · ");
  return [scope, item.kind, item.source, version].filter(Boolean).join(" · ");
}
async function refresh() {
  profile = await api("profile");
  if ($("#snippets").hidden) $("#css-input").value = profile.css || "";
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
    const details = packageDetails(id, item);
    info.append(node("b", item.name), node("p", details));
    for (const note of item.notes) info.append(node("p", note));
    row.append(info);
    if (item.kind === "extension") {
      row.append(button(item.enabled ? "Disable" : "Enable", async () => {
        if (!item.enabled && !confirm("Trust " + item.name + "?\n" + details +
          (item.revision ? "\nSHA-256 " + item.files.main : "") +
          "\nIt can control playback and will run inside Spotify after reload.")) return;
        await api(item.enabled ? "disable" : "enable", {id});
        await refresh();
      }, item.enabled ? "active" : ""));
    } else row.append(button("Choose scheme", () => tab("themes")));
    row.append(button("Remove", async () => {
      if (!confirm("Remove " + item.name + " from Spotify?\n" + details)) return;
      await api("remove", {id});
      await refresh();
    }));
    $("#packages").append(row);
  }
  if (!pending.length && !Object.keys(profile.items).length) $("#packages").append(node("p","Install from Marketplace or import a local JavaScript file.", "empty"));
  drawThemes();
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
      tile.append(node("p", packageDetails(id, item)));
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
      notify("Theme selected. Reload Spotify to apply it.");
    }, active ? "active" : "");
    if (select) select.onchange = () => choose.textContent = "Select";
    tile.append(choose);
    $("#palettes").append(tile);
  }
}
for (const el of $$("[data-apply]")) el.onclick = async () => {
  if (confirm("Reload Spotify now? Playback may pause.")) await api("apply");
};

async function dialogRequest(title, action) {
  const current = ++dialogGeneration;
  content.replaceChildren(node("h2", title));
  if (!modal.open) modal.showModal();
  try {
    const result = await action();
    if (current === dialogGeneration && modal.open) return result;
  } catch (error) {
    if (current === dialogGeneration && modal.open) failure(error);
  }
}
async function inspect(input) {
  const item = await dialogRequest("Downloading…", () => api("inspect",input));
  if (item) promptInstall(item);
  await refresh();
}
function promptInstall(item) {
  dialogGeneration++;
  if (!modal.open) modal.showModal();
  content.replaceChildren(node("small","Download complete"),node("h2",item.name),node("p",item.source + " · " + item.kind));
  if (item.revision) content.append(node("code", "Revision " + item.revision));
  for (const [key, hash] of Object.entries(item.files)) content.append(node("code", key + " · SHA-256 " + hash));
  for (const note of item.notes) content.append(node("p", note));
  if (item.schemes) content.append(node("p", item.schemes.join(" · ")));
  if (item.kind === "extension") content.append(node("p","Installing enables JavaScript from this author. Only continue if you trust the source.","error"));
  content.append(node("p","Install now and restart Spotify’s interface? Playback may pause."));
  const actions = node("div",null,"actions");
  actions.append(button("Install & restart", async () => {
    await api("install",{ticket:item.ticket});
    await api("apply");
  },"primary"),button("Continue browsing",() => {
    dismiss();
    tab("store",false);
    notify("Saved to Installed → Downloads");
  }));
  content.append(actions);
}
async function listing(repo, requestedKind) {
  const result = await dialogRequest("Reading manifest…", () => api("listing", {repo,kind:requestedKind}));
  if (!result) return;
  const {revision,entries} = result;
  if (entries.length === 1 && Object.values(profile.items).some(i =>
    i.kind === requestedKind && i.name === entries[0].name && i.source.toLowerCase() === repo.toLowerCase())) {
    tab("library");
    return;
  }
  if (entries.length === 1) return inspect({repo,kind:requestedKind,revision,name:entries[0].name});
  const a = node("a", "View repository ↗");
  a.href = "https://github.com/" + repo + "/tree/" + revision;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  content.replaceChildren(node("h2",repo),a);
  for (const entry of entries) {
    const row = node("div", null, "row");
    const info = node("div");
    info.append(node("b",entry.name), node("p",entry.description));
    row.append(info,button("Download", () => inspect({repo, kind:requestedKind, revision, name:entry.name}),"download"));
    content.append(row);
  }
}
$("#import").onclick = () => $("#file").click();
$("#file").onchange = async e => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  try { await inspect({file}); } catch (err) { failure(err); }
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
function search() {
  const query = $("#query").value.trim().replace(/^https:\/\/github.com\//, "").replace(/\/$/, "");
  if (/^[\w.-]+\/[\w.-]+$/.test(query)) {
    listing(query,kind).catch(failure);
    if (results?.kind !== kind) topics("", 1);
  } else topics(query, 1);
}
async function topics(query, page) {
  const current = {query,kind,page};
  results = current;
  $("#cards").replaceChildren();
  $("#results").textContent = "Finding repositories…";
  $(".pager").hidden = true;
  try {
    const items = await api("search", current);
    if (current !== results) return;
    $("#results").textContent = !items.length ? "No repositories found" : query ? "Search results" : "Popular " + current.kind + "s";
    let index = 0;
    for (const {repo,description,stars} of items) {
      if (["spicetify/cli","spicetify/marketplace"].includes(repo)) continue;
      const [owner,slug] = repo.split("/");
      const card = node("article",null,"tile");
      const heading = node("h3",slug.replace(/[-_]+/g," ").replace(/(^| )\w/g,c => c.toUpperCase()));
      heading.title = slug;
      const actions = node("div");
      const action = button("↓ Download", () => listing(repo,current.kind),"download");
      actions.append(node("span","★ " + stars.toLocaleString()), action);
      card.append(cover(repo, index++),heading,node("small",owner),node("p",description || repo),actions);
      $("#cards").append(card);
    }
    $(".pager").hidden = items.length < 20 && page === 1;
    $("#prev").disabled = page === 1;
    $("#next").disabled = items.length < 20 || page === 50;
    $("#page").textContent = "Page " + page;
  } catch (e) {
    if (current !== results) return;
    $("#results").textContent = "Catalog unavailable";
    $("#cards").append(node("p",e.message,"empty"));
  }
}
$("#search").onsubmit = event => { event.preventDefault(); search(); };
$("#prev").onclick = () => { topics(results.query, results.page - 1); tab("store"); };
$("#next").onclick = () => { topics(results.query, results.page + 1); tab("store"); };
for (const el of $$("[data-kind]")) el.onclick = () => {
  kind = el.dataset.kind;
  tab("store");
};

async function start() {
  await refresh();
  const target = window.frameElement?.dataset?.tab;
  tab(["library","themes"].includes(target) ? target : "store");
}
start().catch(failure);

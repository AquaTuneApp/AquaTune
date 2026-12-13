// SPDX-License-Identifier: GPL-3.0-only
// Spotify's web client keeps interactive installs in its own origin.
// The desktop CLI exports the shared profile at apply time.
window.AquaTuneCatalog = (() => {
  const base = window.AquaTuneProfile;
  const storageKey = "aquatune.catalog.v1";

  const read = () => JSON.parse(localStorage.getItem(storageKey) || '{"items":{},"overrides":{}}');
  const commit = data => localStorage.setItem(storageKey, JSON.stringify(data));
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const repoPattern = /^[a-zA-Z0-9_-][\w.-]*\/[a-zA-Z0-9_-][\w.-]*$/;
  const token = () => crypto.randomUUID();
  const hash = async data => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),
    n => n.toString(16).padStart(2,"0")).join("");
  async function get(url) {
    const r = await fetch(url,{credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",
      signal: AbortSignal.timeout(18000)});
    check(r.ok, "GitHub HTTP " + r.status + (r.status === 403 ? " · Check your request limit" : ""));
    const bytes = await r.arrayBuffer();
    check(bytes.byteLength < 4194304,"Package exceeds 4 MiB");
    return {text:new TextDecoder("utf-8",{fatal:true}).decode(bytes),bytes};
  }
  const github = async path => JSON.parse((await get("https://api.github.com/" + path)).text);
  async function pin(repo, branch = "HEAD") {
    check(repoPattern.test(repo),"Invalid repository");
    if (/^[0-9a-f]{40}$/.test(branch)) return branch;
    const commits = await github("repos/" + repo + "/commits?per_page=1&sha=" + encodeURIComponent(branch));
    check(/^[0-9a-f]{40}$/.test(commits[0]?.sha),"Missing commit");
    return commits[0].sha;
  }
  function file(repo, revision, path) {
    if (path.startsWith("https://")) {
      const url = new URL(path);
      const [owner,slug] = repo.toLowerCase().split("/");
      check(url.origin === "https://" + owner + ".github.io" &&
        url.pathname.toLowerCase().startsWith("/" + slug + "/"),"External URL outside GitHub Pages");
      return get(url.href);
    }
    const parts = path.replace(/^\.\//,"").split("/");
    check(parts.every(k => k && k !== "." && k !== ".." && !/[:\\%?#\x00-\x1f]/.test(k)),"Invalid package path");
    return get("https://raw.githubusercontent.com/" + repo + "/" + revision + "/" + parts.map(encodeURIComponent).join("/"));
  }
  async function listing(repo, ref) {
    const revision = await pin(repo,ref);
    const data = JSON.parse((await file(repo,revision,"manifest.json")).text);
    const entries = [data].flat().filter(e => typeof e?.name === "string" && (e.schemes || /\.m?js$/i.test(e.main)))
      .map(e => ({...e, kind:e.schemes ? "theme" : "extension"}));
    check(entries.length,"No installable packages in manifest");
    return {revision,entries};
  }
  function parseThemes(text) {
    const result = Object.create(null);
    let current;
    for (let line of text.split(/\r?\n/)) {
      line = line.trim();
      const section = line.match(/^\[([^\]]+)\]/);
      if (section) { current = result[section[1]] = {}; continue; }
      if (!current || !line || /^[;#]/.test(line)) continue;
      const pair = line.match(/^([\w-]+)\s*=\s*([^;]*)(?:;.*)?$/);
      if (!pair || !pair[2].trim()) continue;
      const value = pair[2].trim().replace(/^#/,"").toLowerCase();
      let hex = value;
      if (/^\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}$/.test(value)) {
        const channels = value.split(",").map(Number);
        check(channels.every(n => n <= 255),"Invalid RGB channel");
        hex = channels.map(n => n.toString(16).padStart(2,"0")).join("");
      }
      check(/^(?:[0-9a-f]{3}){1,2}$/.test(hex), "Unsupported color " + value);
      current[pair[1].toLowerCase()] = "#" + (hex.length === 3 ? hex.replace(/./g,"$&$&") : hex);
    }
    check(Object.keys(result).length,"No color schemes");
    return result;
  }
  async function inspect(input) {
    let entry, revision, source = input.repo;
    const files = {}, content = {}, notes = [];
    if ("code" in input) {
      check(/\.m?js$/i.test(input.name),"Select a JavaScript file");
      source = input.name;
      entry = {kind:"extension",name:input.name.replace(/\.m?js$/i,""), main:input.name};
      content.main = input.code;
      files.main = await hash(new TextEncoder().encode(input.code));
    } else {
      const catalog = await listing(input.repo,input.revision);
      entry = catalog.entries.find(e => e.name === input.name);
      check(entry,"Package unavailable");
      if ("aquatune" in entry)
        check(entry.aquatune?.api === window.AquaTune.apiVersion, "Unsupported AquaTune API");
      revision = entry.branch ? await pin(input.repo,entry.branch) : catalog.revision;
      for (const k of entry.kind === "theme" ? ["schemes","usercss"] : ["main"]) {
        if (!entry[k]) continue;
        const {text,bytes} = await file(input.repo,revision,entry[k]);
        check(!/^\s*<(?:html|!doctype)/i.test(text),"Unexpected HTML file");
        content[k] = text;
        files[k] = await hash(bytes);
      }
      if (entry.include) notes.push("Theme scripts require separate installation.");
    }
    if (content.main) {
      if (/\bimport\s*\(/.test(content.main)) notes.push("Downloads additional code at runtime. The checksum covers only the loader.");
      if (source.toLowerCase() === "spikerko/spicy-lyrics") notes.push("Spicy Lyrics may require a Spotify session API unavailable in AquaTune. The author requests consent before use.");
      const missing = [...content.main.matchAll(/\bSpicetify\s*\.\s*([A-Za-z_]\w*)/g)]
        .map(m => m[1]).filter(k => !(k in (window.Spicetify || {})));
      if (missing.length) notes.push("Additional APIs required: " + [...new Set(missing)].join(", "));
    }
    const ticket = token();
    const data = read();
    const meta = {kind:entry.kind, name:entry.name, files, notes, source, revision, enabled:false};
    if ("aquatune" in entry) meta.aquatune = {api:entry.aquatune.api};
    meta.module = /\.mjs$/i.test(entry.main);
    if (content.schemes) meta.schemes = Object.keys(parseThemes(content.schemes));
    data.downloads ||= {};
    data.downloads[ticket] = {...meta,content};
    commit(data);
    return {...meta,ticket};
  }
  function profile(data) {
    const items = {...base.items,...data.items};
    for (const [key,enabled] of Object.entries(data.overrides)) {
      if (!(key in base.items)) continue;
      if (enabled === null) delete items[key];
      else items[key] = {...items[key],enabled};
    }
    return {...base,items,active:[],css:data.css || '',downloads:data.downloads || {},theme:data.theme || base.theme,scheme:data.theme ? data.scheme : base.scheme};
  }
  async function request(op, input) {
    const data = read();
    const p = profile(data);
    const key = input.id;
    if (op === "profile") return p;
    if (op === "search") {
      const params = new URLSearchParams({q:("topic:spicetify-" + input.kind + "s " + input.query).trim(),
        per_page:20,page:input.page,sort:"stars"});
      const result = await github("search/repositories?" + params);
      return result.items.map(r => ({repo:r.full_name,stars:r.stargazers_count,description:r.description}));
    }
    if (op === "listing") return listing(input.repo);
    if (op === "inspect") return inspect(input);
    if (op === "css") {
      check(typeof input.css === "string" && input.css.length <= 65536, "CSS must be at most 64 KiB");
      data.css = input.css;
      commit(data);
      applyCSS(data.css);
      return;
    }
    if (op === "install") {
      const pkg = data.downloads?.[input.ticket];
      check(pkg,"Review package again");
      check(!Object.values(p.items).some(other => other.name === pkg.name),"Already installed");
      const id = token();
      pkg.enabled = input.activate && pkg.kind === "extension";
      if (input.activate && pkg.kind === "theme") {
        data.theme = id; data.scheme = pkg.schemes[0];
      }
      data.items[id] = pkg;
      delete data.downloads[input.ticket];
    } else if (op === "discard") {
      delete data.downloads[input.ticket];
    } else if (op === "enable" || op === "disable" || op === "remove") {
      if (Object.hasOwn(base.items,key)) data.overrides[key] = op === "remove" ? null : op === "enable";
      else if (op === "remove") delete data.items[key];
      else data.items[key].enabled = op === "enable";
      if (op === "remove" && p.theme === key) { data.theme = "lagoon"; data.scheme = null; }
    } else if (op === "theme") {
      data.theme = key;
      data.scheme = input.scheme || null;
    } else if (op === "apply") {
      location.reload();
      return;
    } else throw Error("Use the desktop CLI to restore original files.");
    commit(data);
  }
  function applyCSS(text) {
    document.getElementById("aquatune-snippets")?.remove();
    if (!text) return;
    const style = document.createElement("style");
    style.id = "aquatune-snippets";
    style.textContent = text;
    document.head.append(style);
  }
  function activate() {
    const data = read();
    const p = profile(data);
    const extensions = Object.values(p.items).filter(i => i.kind === "extension" && i.enabled);
    Object.assign(window.Spicetify.Config, {current_theme:p.items[p.theme]?.name || p.theme,
      color_scheme:p.scheme || "", extensions:extensions.map(i=>i.name), custom_apps:[]});
    if (p.theme) {
      const selected = p.items[p.theme]?.content;
      const defaults = p.builtins[p.theme] || p.builtins.lagoon;
      const colors = Object.fromEntries(p.roles.map((key,i) => [key, "#" + defaults[i]]));
      if (selected?.schemes) {
        const schemes = parseThemes(selected.schemes);
        Object.assign(colors, schemes[p.scheme] || Object.values(schemes)[0]);
      }
      for (const [k,v] of Object.entries(colors || {})) {
        const set = (name,value) => document.documentElement.style.setProperty("--spice-" + name,value);
        set(k,v);
        set("rgb-" + k,v.slice(1).match(/../g).map(x => parseInt(x,16)).join(","));
      }
      if (selected?.usercss) {
        const style = document.createElement("style");
        style.textContent = selected.usercss;
        document.head.append(style);
      }
    }
    applyCSS(p.css);
    for (const item of extensions) {
      window.AquaTuneLoad(item, msg => window.Spicetify.showNotification(msg, true));
    }
  }
  return {request,activate};
})();

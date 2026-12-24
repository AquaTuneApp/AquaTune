// SPDX-License-Identifier: GPL-3.0-only
// Spotify's web client keeps interactive installs in its own origin.
// The desktop CLI exports the shared profile at apply time.
window.AquaTuneCatalog = (() => {
  const base = window.AquaTuneProfile;
  const storageKey = "aquatune.catalog.v1";

  const read = () => JSON.parse(localStorage.getItem(storageKey) || '{"items":{},"overrides":{}}');
  const commit = data => localStorage.setItem(storageKey, JSON.stringify(data));
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const isRepo = value => /^[a-zA-Z0-9_-][\w.-]*\/[a-zA-Z0-9_-][\w.-]*$/.test(value);
  const isShared = key => Object.hasOwn(base.items, key);
  const installed = (items, kind, name, source, files) => Object.values(items).some(item =>
    item.kind === kind && item.name === name && item.source.toLowerCase() === source.toLowerCase() &&
    (isRepo(source) || item.files.main === files?.main));
  const token = () => crypto.randomUUID();
  const maxFile = 4 * 1024 * 1024;
  const decode = bytes => new TextDecoder("utf-8",{fatal:true}).decode(bytes);
  const hash = async data => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),
    n => n.toString(16).padStart(2,"0")).join("");
  async function get(url) {
    const r = await fetch(url,{credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",
      signal: AbortSignal.timeout(18000)});
    check(r.ok, "GitHub HTTP " + r.status + (r.status === 403 ? " · Check your request limit" : ""));
    const chunks = [];
    let size = 0;
    for await (const chunk of r.body) {
      size += chunk.byteLength;
      check(size <= maxFile,"Package exceeds 4 MiB");
      chunks.push(chunk);
    }
    const bytes = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk,offset);
      offset += chunk.byteLength;
    }
    return {text:decode(bytes),bytes};
  }
  const github = async path => JSON.parse((await get("https://api.github.com/" + path)).text);
  async function pin(repo, branch = "HEAD") {
    check(isRepo(repo),"Invalid repository");
    check(typeof branch === "string" && /^[\p{L}\p{N}_./+-]{1,200}$/u.test(branch),"Invalid GitHub ref");
    check(!branch.includes("..") && !branch.endsWith(".") &&
      branch.split("/").every(part => part && !part.startsWith(".") && !part.endsWith(".lock")), "Invalid GitHub ref");
    if (/^[0-9a-f]{40}$/.test(branch)) return branch;
    const commits = await github("repos/" + repo + "/commits?per_page=1&sha=" + encodeURIComponent(branch));
    check(/^[0-9a-f]{40}$/.test(commits[0]?.sha),"Missing commit");
    return commits[0].sha;
  }
  function file(repo, revision, path) {
    const parts = path.replace(/^\.\//,"").split("/");
    check(parts.every(k => k && k !== "." && k !== ".." && !/[:\\%?#\x00-\x1f]/.test(k)),"Invalid package path");
    return get("https://raw.githubusercontent.com/" + repo + "/" + revision + "/" + parts.map(encodeURIComponent).join("/"));
  }
  async function listing(repo, kind, ref) {
    const revision = await pin(repo,ref);
    const data = JSON.parse((await file(repo,revision,"manifest.json")).text);
    const entries = [data].flat().filter(e => typeof e?.name === "string" && (e.schemes || /\.m?js$/i.test(e.main)))
      .map(e => ({...e, kind:"schemes" in e ? "theme" : "extension"}))
      .filter(e => e.kind === kind);
    check(entries.length,"No " + kind + " found in manifest");
    check(new Set(entries.map(e => e.name.toUpperCase())).size === entries.length,
      "Duplicate package names in manifest.json");
    return {revision,entries};
  }
  function parseThemes(text) {
    if (Array.isArray(text)) return new Map(text);
    const result = new Map(), defaults = new Map();
    let current;
    for (let line of text.split(/\r?\n/)) {
      line = line.trim();
      if (!line || /^[;#]/.test(line)) continue;
      const section = line.match(/^\[(.+)\]/);
      if (section) {
        const name = section[1];
        if (name === "DEFAULT") current = defaults;
        else {
          if (!result.has(name)) result.set(name,new Map());
          current = result.get(name);
        }
        continue;
      }
      const pair = line.match(/^([^:=]+?)\s*[:=]\s*(.*)$/);
      check(current && pair,"Cannot parse color.ini");
      if (/^[\w-]+$/.test(pair[1])) current.set(pair[1].toLowerCase(),pair[2].trim());
    }
    check(result.size,"No color schemes");
    for (const [name,values] of result) {
      const colors = Object.create(null);
      for (const [key,raw] of new Map([...defaults,...values])) {
        if (!raw) continue;
        const value = raw.split(";",1)[0].trim().replace(/^#+/,"").toLowerCase();
        let hex = value;
        if (/^\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}$/.test(value)) {
          const channels = value.split(",").map(Number);
          check(channels.every(n => n <= 255),"Invalid RGB channel");
          hex = channels.map(n => n.toString(16).padStart(2,"0")).join("");
        }
        check(/^(?:[0-9a-f]{3}){1,2}$/.test(hex), "Unsupported color " + value);
        colors[key] = "#" + (hex.length === 3 ? hex.replace(/./g,"$&$&") : hex);
      }
      result.set(name,colors);
    }
    return result;
  }
  async function inspect(input) {
    let entry, revision, source = input.repo;
    const files = {}, content = {}, notes = [];
    if (input.file) {
      source = input.file.name;
      check(/\.m?js$/i.test(source),"Select a JavaScript file");
      check(input.file.size <= maxFile,"Package exceeds 4 MiB");
      entry = {kind:"extension",name:source.replace(/\.m?js$/i,""), main:source};
      const bytes = await input.file.arrayBuffer();
      content.main = decode(bytes);
      files.main = await hash(bytes);
    } else {
      const catalog = await listing(input.repo,input.kind,input.revision);
      entry = catalog.entries.find(e => e.name === input.name);
      check(entry,"Package unavailable");
      if ("aquatune" in entry)
        check(entry.aquatune?.api === window.AquaTune.apiVersion, "Unsupported AquaTune API");
      revision = "branch" in entry ? await pin(input.repo,entry.branch) : catalog.revision;
      for (const k of entry.kind === "theme" ? ["schemes","usercss"] : ["main"]) {
        if (k === "usercss" && !entry[k]) continue;
        const suffix = {main:/\.m?js$/i, schemes:/\.ini$/i, usercss:/\.css$/i}[k];
        check(typeof entry[k] === "string" && suffix.test(entry[k]),"Invalid " + k + " file");
        const {text,bytes} = await file(input.repo,revision,entry[k]);
        content[k] = text;
        files[k] = await hash(bytes);
      }
      if (entry.include) notes.push("Theme scripts require separate installation.");
    }
    check(!Object.values(content).some(text => /^\s*<(?:html|!doctype)/i.test(text)),"Unexpected HTML file");
    if (content.main) {
      const literals = /(?:^|(?<=[=(:,!&|?;{}\[])|(?<==>)|\breturn\b)\s*\/(?![\/*])(?:\\.|\[(?:\\.|[^\]\\\r\n])*\]|[^\/\\\[\r\n])+\/[dgimsuvy]*|\/\/[^\r\n\u2028\u2029]*|\/\*.*?\*\/|'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`/gs;
      const code = content.main.replace(literals, token => {
        if (token[0] !== "`") return " ";
        return Array.from(token.matchAll(/(?<!\\)\$\{(.*?)\}/gs), m => m[1].replace(literals, " ")).join(" ");
      });
      if (/\bimport\s*\(/.test(code)) notes.push("Downloads additional code at runtime. The checksum covers only the loader.");
      if (source.toLowerCase() === "spikerko/spicy-lyrics") notes.push("Spicy Lyrics may require a Spotify session API unavailable in AquaTune. The author requests consent before use.");
      const missing = [...code.matchAll(/\bSpicetify\s*\.\s*([A-Za-z_]\w*)/g)]
        .map(m => m[1]).filter(k => !(k in (window.Spicetify || {})));
      if (missing.length) notes.push("Additional APIs required: " + [...new Set(missing)].join(", "));
    }
    const ticket = token();
    const data = read();
    const meta = {kind:entry.kind, name:entry.name, files, notes, source, revision, enabled:false};
    if ("aquatune" in entry) meta.aquatune = {api:entry.aquatune.api};
    meta.module = /\.mjs$/i.test(entry.main);
    if (entry.kind === "theme") meta.schemes = [...parseThemes(content.schemes).keys()];
    data.downloads ||= {};
    data.downloads[ticket] = {...meta,content};
    commit(data);
    return {...meta,ticket};
  }
  function profile(data) {
    const items = {...data.items,...base.items};
    for (const [key,override] of Object.entries(data.overrides)) {
      if (!isShared(key)) continue;
      const denied = override === false || override === null;
      if (!denied && (!base.items[key].identity || override?.identity !== base.items[key].identity)) continue;
      const enabled = denied ? override : override.enabled;
      if (enabled === null) delete items[key];
      else items[key] = {...items[key],enabled};
    }
    const selected = data.theme;
    const local = Object.hasOwn(base.builtins, selected) || (items[selected]?.kind === "theme" &&
      (!isShared(selected) || data.themeIdentity === items[selected].identity));
    let theme = local ? selected : base.theme;
    if (!Object.hasOwn(base.builtins,theme) && items[theme]?.kind !== "theme") theme = "lagoon";
    const scheme = items[theme] ? (local ? data.scheme : base.scheme) ?? items[theme].schemes[0] : null;
    return {...base,items,css:data.css || "",downloads:data.downloads || {},theme,scheme};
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
    if (op === "listing") return listing(input.repo,input.kind);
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
      check(!installed(p.items, pkg.kind, pkg.name, pkg.source, pkg.files),"Already installed");
      const id = "local:" + token();
      pkg.enabled = pkg.kind === "extension";
      if (pkg.kind === "theme") {
        data.theme = id; data.scheme = pkg.schemes[0]; delete data.themeIdentity;
      }
      data.items[id] = pkg;
      delete data.downloads[input.ticket];
    } else if (op === "discard") {
      delete data.downloads[input.ticket];
    } else if (op === "enable" || op === "disable" || op === "remove") {
      check(Object.hasOwn(p.items,key),"Package unavailable");
      if (isShared(key)) data.overrides[key] = {
        identity:base.items[key].identity, enabled:op === "remove" ? null : op === "enable"
      };
      else if (op === "remove") delete data.items[key];
      else data.items[key].enabled = op === "enable";
      if (op === "remove" && data.theme === key) { delete data.theme; delete data.themeIdentity; delete data.scheme; }
    } else if (op === "theme") {
      check(Object.hasOwn(base.builtins,key) || p.items[key]?.kind === "theme","Theme unavailable");
      check(input.scheme == null || p.items[key]?.schemes.includes(input.scheme),"Scheme unavailable");
      data.theme = key;
      data.themeIdentity = base.items[key]?.identity;
      data.scheme = input.scheme ?? null;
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
    const p = profile(read());
    const seen = new Set();
    const extensions = Object.values(p.items).filter(item => {
      if (item.kind !== "extension" || !item.enabled) return false;
      const source = item.revision ? item.source.toLowerCase() : item.source;
      const files = Object.keys(item.files).sort().map(key => [key, item.files[key]]);
      const identity = JSON.stringify([source, item.revision, item.kind, item.name, files]);
      if (seen.has(identity)) return false;
      seen.add(identity);
      return true;
    });
    Object.assign(window.Spicetify.Config, {current_theme:p.items[p.theme]?.name || p.theme,
      color_scheme:p.scheme || "", extensions:extensions.map(i=>i.name), custom_apps:[]});
    if (p.theme) {
      const selected = p.items[p.theme]?.content;
      const defaults = p.builtins[p.theme] || p.builtins.lagoon;
      const colors = Object.fromEntries(p.roles.map((key,i) => [key, "#" + defaults[i]]));
      if (selected?.schemes) {
        const schemes = parseThemes(selected.schemes);
        Object.assign(colors, schemes.get(p.scheme) || schemes.values().next().value);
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
  return {request,activate,isShared,installed,isRepo};
})();

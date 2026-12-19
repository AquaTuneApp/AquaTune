// SPDX-License-Identifier: GPL-3.0-only
// The vendor object is private to this script. Preserve the player's own React globals.
window.AquaTuneBrowser = function (version, hostVersion) {
  const api = window.Spicetify;
  const {React, ReactDOM, ReactDOMServer} = vendor;
  if (React && ReactDOM && ReactDOMServer) {
    const jsx = (type, props, key) => React.createElement(type,
      key === undefined ? props : {...props, key});
    Object.assign(api, {React, ReactDOM, ReactDOMServer,
      ReactJSX: {Fragment: React.Fragment, jsx, jsxs: jsx, jsxDEV: jsx}});
  }
  api.Config.version = version;
  api.Platform.version = hostVersion || navigator.userAgent.match(/Spotify[ /]([\w.-]+)/i)?.[1] || "0.0.0";
  function loaded(value) {
    const active = new Set();
    const event = Promise.resolve(value);
    event.on = (handler, callback) => {
      const fn = typeof handler === "function" ? handler : callback;
      if (typeof fn !== "function") throw TypeError("Expected a ready callback");
      active.add(fn);
      queueMicrotask(() => { if (active.delete(fn)) fn(value); });
      return () => active.delete(fn);
    };
    event.once = event.on;
    event.off = (handler, callback) => active.delete(callback || handler);
    return event;
  }
  api.Events = {platformLoaded: loaded(api.Platform)};
  const subscribers = new Set();
  const currentLocation = () => history.state?.aquatuneLocation ||
    {pathname:location.pathname, search:location.search, hash:location.hash, state:null, key:"initial"};
  let lastURL = location.href;
  function notify(action) {
    lastURL = location.href;
    const current = currentLocation();
    Object.assign(api.Platform.History, {location:current, action});
    for (const cb of [...subscribers]) {
      try { cb({...current, location:current, action}, action); }
      catch (error) { api.showNotification(error.message, true); }
    }
  }
  function navigate(path, data, replace = false) {
    const request = typeof path === "string" ? {pathname:path} : path;
    const target = new URL(request.pathname ?? location.pathname, location.href);
    if (target.origin !== location.origin || target.protocol !== location.protocol || target.username || target.password)
      throw Error("Expected an in-app location");
    if (request.search !== undefined) target.search = request.search;
    if (request.hash !== undefined) target.hash = request.hash;
    const entry = {pathname:target.pathname, search:target.search, hash:target.hash,
      state:request.state ?? data ?? null, key:crypto.randomUUID()};
    const state = {...history.state, aquatuneLocation:entry};
    delete state.aquatuneMarketplace;
    // Keep the native web host on its single permitted document.
    const url = window.AquaTune.client === "spotify" ? target.href : location.href;
    history[replace ? "replaceState" : "pushState"](state, "", url);
    notify(replace ? "REPLACE" : "PUSH");
  }
  api.Platform.History = {
    location: currentLocation(), action:"POP",
    listen(fn) { subscribers.add(fn); return () => subscribers.delete(fn); },
    push: (path, state) => navigate(path, state), replace: (path, state) => navigate(path, state, true),
    go: delta => history.go(delta), goBack: () => history.back(), goForward: () => history.forward()
  };
  window.addEventListener("popstate", () => notify("POP"));
  if (window.AquaTune.client === "spotify") setInterval(() => {
    if (lastURL !== location.href) notify("PUSH");
  }, 400);
  // Public, CORS-enabled endpoints only. Never attach cookies or session tokens.
  async function request(method, url, body) {
    const target = new URL(url);
    if (target.protocol !== "https:" || target.username || target.password)
      throw Error("AquaTune supports public HTTPS endpoints only");
    const res = await fetch(target, {
      method, credentials: "omit", referrerPolicy: "no-referrer",
      ...(body == null ? {} : {headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)})
    });
    if (!res.ok) throw Error("HTTP " + res.status);
    return res.status === 204 ? null : res.json();
  }
  api.CosmosAsync = {};
  for (const method of ["get", "post", "put", "patch", "del"]) {
    api.CosmosAsync[method] = (url, body) => request(method === "del" ? "DELETE" : method.toUpperCase(), url, body);
  }
  api.Events.webpackLoaded = loaded();
  api.Snackbar = {enqueueSnackbar: msg => api.showNotification(msg)};
  api.Platform.PlayerAPI.getProgress = api.Player.getProgress;
  api.Platform.PlayerAPI.getDuration = api.Player.getDuration;
  api.Platform.PlayerAPI.isPlaying = api.Player.isPlaying;
  api.Platform.PlayerAPI.togglePlay = api.Player.togglePlay;
  api.Platform.PlayerAPI.play = api.Player.play;
  return api;
};

window.AquaTuneLoad = function (item, report) {
  const script = document.createElement("script");
  if (item.module) script.type = "module";
  script.dataset.aquatune = item.name;
  script.textContent = item.content.main;
  script.onerror = () => report("Failed to load " + item.name);
  document.body.append(script);
};

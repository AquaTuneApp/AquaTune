// SPDX-License-Identifier: GPL-3.0-only
window.startExtension = (item, config, initial, palette) => {
  const find = id => document.getElementById(id);
  for (const [key,color] of Object.entries(palette)) {
    document.documentElement.style.setProperty("--spice-" + key, color);
    document.documentElement.style.setProperty("--spice-rgb-" + key,
      color.slice(1).match(/../g).map(x => parseInt(x,16)).join(","));
  }
  find("name").textContent = item.name;
  find("notice").textContent = item.notes.join(" ");
  const send = (action, value) => window.webkit.messageHandlers.player.postMessage(JSON.stringify({action, value}));
  const update = AquaTuneBridge({root:find("controls"), storage:localStorage, initial, send, config,
    client:"spotifast", mode:"web"});
  AquaTuneBrowser(config.version);
  find("play").onclick = () => Spicetify.Player.togglePlay();
  window.updatePlayer = (state, current) => {
    Object.assign(config, current);
    update(state);
    find("play").textContent = state.playing ? "Pause" : "Play";
    find("title").textContent = state.title ? state.title + " · " + state.artist :
      state.connected ? "Select a track" : "Waiting for Spotifast";
    find("progress").value = Spicetify.Player.getProgressPercent();
  };
  updatePlayer(initial,config);
  const report = message => { find("notice").textContent = String(message).slice(0, 200); };
  window.addEventListener("error", event => { if (event.message) report(event.message); });
  window.addEventListener("unhandledrejection", event => report(event.reason?.message || "Extension request failed."));
  AquaTuneLoad(item, report);
};

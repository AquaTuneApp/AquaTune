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
  const report = message => { find("notice").textContent = String(message).slice(0, 200); };
  const send = (action, value) => window.webkit.messageHandlers.player.postMessage(JSON.stringify({action, value}));
  const actions = [];
  const dispatch = action => {
    if (!actions.length) send("refresh");
    actions.push(action);
  };
  const update = AquaTuneBridge({root:find("controls"), storage:localStorage, initial, send, config,
    client:"spotifast", mode:"web", dispatch});
  AquaTuneBrowser(config.version);
  find("play").onclick = () => Spicetify.Player.togglePlay();
  window.updatePlayer = (state, current, refresh) => {
    Object.assign(config, current);
    if (state.error) {
      find("title").textContent = state.error;
      if (refresh) actions.length = 0;
      return;
    }
    const changed = update(state);
    find("play").textContent = state.playing ? "Pause" : "Play";
    find("title").textContent = state.title ? state.title + " · " + state.artist : "Select a track";
    find("progress").value = Spicetify.Player.getProgressPercent();
    if (refresh) {
      const action = actions.shift();
      if (changed) report("Playback changed. Choose an action again.");
      else action?.();
      if (actions.length) send("refresh");
    }
  };
  updatePlayer(initial,config);
  window.addEventListener("error", event => { if (event.message) report(event.message); });
  window.addEventListener("unhandledrejection", event => report(event.reason?.message || "Extension request failed."));
  AquaTuneLoad(item, report);
};

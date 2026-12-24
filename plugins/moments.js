// SPDX-License-Identifier: GPL-3.0-only
// Save moments in a track and jump back to them whenever it plays again.
AquaTune.register({
  id: "moments",
  setup({player, settings, ui, on, notify}) {
    const saved = settings.get("moments", []);
    let moments = Array.isArray(saved) ? saved : [];
    let shown = [];
    const time = ms => Math.floor(ms / 60000) + ":" + String(Math.floor(ms / 1000) % 60).padStart(2, "0");
    const same = (item, track) => item.title === track.title && item.artist === track.artist;
    const current = track => track ? moments.filter(item => same(item, track)).sort((a, b) => a.ms - b.ms) : [];

    function draw({track}) {
      for (const button of shown) button.remove();
      const items = current(track);
      shown = items.map(item => ui.button({
        label: "Go to " + time(item.ms),
        onClick(state) {
          if (!state.track || !same(item, state.track)) return notify("The track has changed");
          player.seek(item.ms);
        }
      }));
      if (items.length) shown.push(ui.button({
        label: "Forget moments in this track",
        onClick(state) {
          if (!state.track) return;
          moments = moments.filter(item => !same(item, state.track));
          settings.set("moments", moments);
          draw(state);
          notify("Moments removed");
        }
      }));
    }
    ui.button({
      label: "Save this moment",
      onClick(state) {
        const {track} = state;
        if (!track) return notify("Select a track first");
        const ms = Math.floor(state.positionMs / 1000) * 1000;
        const items = current(track);
        if (items.some(item => item.ms === ms)) return notify("Already saved");
        if (items.length >= 8) return notify("Up to 8 moments fit in one track");
        moments.push({title:track.title, artist:track.artist, ms});
        if (moments.length > 300) moments.shift();
        settings.set("moments", moments);
        draw(state);
        notify("Saved " + time(ms));
      }
    });
    draw(player.snapshot());
    on("track", draw);
  }
});

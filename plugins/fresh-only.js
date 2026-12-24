// SPDX-License-Identifier: GPL-3.0-only
// Skip tracks that were already heard in the last 24 hours.
AquaTune.register({
  id: "fresh-only",
  setup({player, settings, ui, on, notify}) {
    const DAY = 24 * 3600000;
    const stored = settings.get("heard", []);
    let history = Array.isArray(stored) ? stored : [];
    let enabled = settings.get("enabled", false) === true;
    let recent = [], song = null, last = 0, listened = 0, noted = false;
    const name = track => track ? track.title + "\n" + track.artist : null;
    const label = () => "Fresh only · " + (enabled ? "on" : "off");

    function arrive(state) {
      if (name(state.track) === song) return;
      song = name(state.track);
      last = state.positionMs;
      listened = 0;
      noted = false;
      const now = Date.now();
      history = history.filter(item => now - item.at < DAY);
      if (!enabled || !state.track || !state.playing || !history.some(item => item.song === song)) return;
      recent = recent.filter(at => now - at < 60000);
      // Everything in a short playlist may be familiar. Keep playing instead of skipping forever.
      if (recent.length >= 10) {
        recent = [];
        enabled = false;
        settings.set("enabled", false);
        button.label = label();
        return notify("No fresh tracks found. Fresh Only is off", true);
      }
      recent.push(now);
      notify("Heard recently · " + state.track.title);
      player.next();
    }
    function listen(state) {
      arrive(state);
      const passed = state.positionMs - last;
      last = state.positionMs;
      if (noted || !state.track || passed <= 0 || passed > 10000) return;
      listened += passed;
      if (listened < 30000) return;
      noted = true;
      history = history.filter(item => item.song !== song);
      history.push({song, at:Date.now()});
      history = history.slice(-500);
      settings.set("heard", history);
    }
    const button = ui.button({
      label: label(),
      onClick() {
        enabled = !enabled;
        recent = [];
        settings.set("enabled", enabled);
        button.label = label();
        notify(enabled ? "Tracks heard in the last 24 hours will be skipped" : "Fresh Only is off");
      }
    });
    // Never skip the track that is already playing when the plugin starts.
    song = name(player.snapshot().track);
    last = player.snapshot().positionMs;
    on("track", arrive);
    on("progress", listen);
  }
});

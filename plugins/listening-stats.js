// SPDX-License-Identifier: GPL-3.0-only
// Count listening time, tracks and artists. Everything stays in the plugin's local settings.
AquaTune.register({
  id: "listening-stats",
  setup({player, settings, ui, on, notify}) {
    const empty = () => ({totalMs:0, day:"", dayMs:0, tracks:[]});
    const saved = settings.get("stats", null);
    let stats = saved && Array.isArray(saved.tracks) ? saved : empty();
    let song = null, last = 0, heard = 0, unsaved = 0, counted = false;
    const today = () => {
      const now = new Date();
      return now.getFullYear() + "-" + (now.getMonth() + 1) + "-" + now.getDate();
    };
    const time = ms => {
      const minutes = Math.floor(ms / 60000);
      return minutes < 60 ? minutes + " min" : Math.floor(minutes / 60) + " h " + minutes % 60 + " min";
    };
    const name = track => track ? track.title + "\n" + track.artist : null;

    function save() {
      unsaved = 0;
      // Keep the most played and the most recent entries within the storage limit.
      if (stats.tracks.length > 400) {
        const recent = stats.tracks.slice(-100);
        const top = stats.tracks.slice(0, -100).sort((a, b) => b.plays - a.plays).slice(0, 250);
        stats.tracks = top.concat(recent);
      }
      settings.set("stats", stats);
    }
    function begin(state) {
      if (name(state.track) === song) return;
      if (unsaved) save();
      song = name(state.track);
      last = state.positionMs;
      heard = 0;
      counted = false;
    }
    function count(track) {
      counted = true;
      const index = stats.tracks.findIndex(item => name(item) === song);
      const item = index < 0 ? {title:track.title, artist:track.artist, plays:0} : stats.tracks.splice(index, 1)[0];
      item.plays++;
      stats.tracks.push(item);
      save();
    }
    function listen(state) {
      begin(state);
      const passed = state.positionMs - last;
      last = state.positionMs;
      if (passed < 0) {
        // The same track started again.
        if (state.positionMs < 5000) { heard = 0; counted = false; }
        return;
      }
      // A larger step is a seek, not listening.
      if (!state.track || passed === 0 || passed > 10000) return;
      const day = today();
      if (stats.day !== day) { stats.day = day; stats.dayMs = 0; }
      stats.totalMs += passed;
      stats.dayMs += passed;
      heard += passed;
      unsaved += passed;
      if (!counted && heard >= 30000) count(state.track);
      else if (unsaved >= 30000) save();
      show();
    }
    const button = ui.button({
      label: "Listening time",
      onClick: () => notify("Total " + time(stats.totalMs) + " · " + stats.tracks.length + " tracks")
    });
    function show() {
      const label = "Today · " + time(stats.day === today() ? stats.dayMs : 0);
      if (button.label !== label) button.label = label;
    }
    function top(items) {
      if (!items.length) return notify("Play a track for 30 seconds first");
      notify(items.sort((a, b) => b.plays - a.plays).slice(0, 5)
        .map((item, i) => (i + 1) + ". " + item.label + " (" + item.plays + ")").join("  "), false, 9000);
    }
    ui.button({
      label: "Top tracks",
      onClick: () => top(stats.tracks.map(({title, plays}) => ({label:title, plays})))
    });
    ui.button({
      label: "Top artists",
      onClick() {
        const artists = new Map();
        for (const {artist, plays} of stats.tracks) if (artist) artists.set(artist, (artists.get(artist) || 0) + plays);
        top(Array.from(artists, ([label, plays]) => ({label, plays})));
      }
    });
    let confirm = 0;
    ui.button({
      label: "Clear statistics",
      onClick() {
        if (Date.now() - confirm > 10000) {
          confirm = Date.now();
          return notify("Press again to delete all statistics");
        }
        confirm = heard = 0;
        stats = empty();
        save();
        show();
        notify("Statistics deleted");
      }
    });
    begin(player.snapshot());
    show();
    on("track", begin);
    on("progress", listen);
    return () => { if (unsaved) save(); };
  }
});

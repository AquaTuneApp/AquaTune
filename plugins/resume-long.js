// SPDX-License-Identifier: GPL-3.0-only
// Continue podcasts, mixes and other long tracks where you stopped.
AquaTune.register({
  id: "resume-long",
  setup({player, settings, ui, on, notify}) {
    const LONG = 15 * 60000;
    const stored = settings.get("positions", []);
    let positions = Array.isArray(stored) ? stored : [];
    let pending = null, written = 0;
    const time = ms => Math.floor(ms / 60000) + ":" + String(Math.floor(ms / 1000) % 60).padStart(2, "0");
    const same = (item, track) => item.title === track.title && item.artist === track.artist;

    function arrive({track}) {
      pending = track ? positions.find(item => same(item, track)) || null : null;
      written = 0;
    }
    function follow(state) {
      const {track, positionMs, durationMs} = state;
      if (!track || durationMs < LONG) return;
      if (pending && same(pending, track)) {
        const {ms} = pending;
        pending = null;
        // Jump only from the start, so an intentional position is left alone.
        if (positionMs < 10000 && ms < durationMs) {
          player.seek(Math.max(0, ms - 3000));
          return notify("Resumed at " + time(ms));
        }
      }
      if (positionMs < 30000 || Math.abs(positionMs - written) < 10000) return;
      written = positionMs;
      positions = positions.filter(item => !same(item, track));
      if (positionMs < durationMs - 60000) positions.push({title:track.title, artist:track.artist, ms:positionMs});
      positions = positions.slice(-100);
      settings.set("positions", positions);
    }
    ui.button({
      label: "Start from the beginning",
      onClick({track}) {
        if (!track) return notify("Select a track first");
        pending = null;
        positions = positions.filter(item => !same(item, track));
        settings.set("positions", positions);
        player.seek(0);
      }
    });
    arrive(player.snapshot());
    on("track", arrive);
    on("progress", follow);
    on("playback", follow);
  }
});

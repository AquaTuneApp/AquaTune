// SPDX-License-Identifier: GPL-3.0-only
// Repeat one part of a track. Set A, set B, then stop.
AquaTune.register({
  id: "loop-section",
  setup({player, ui, on, notify}) {
    const time = ms => Math.floor(ms / 60000) + ":" + String(Math.floor(ms / 1000) % 60).padStart(2, "0");
    const name = ({track}) => track ? track.title + "\n" + track.artist : null;
    let start = null, end = null, song = null, jumped = 0;

    function reset() {
      start = end = song = null;
      button.label = "Loop · set A";
    }
    const button = ui.button({
      label: "Loop · set A",
      onClick(state) {
        if (!state.track) return notify("Select a track first");
        if (end !== null) return reset();
        // Seeking works in whole seconds, so keep both points on that grid.
        const now = Math.floor(state.positionMs / 1000) * 1000;
        if (start === null) {
          start = now;
          song = name(state);
          button.label = "Loop · set B";
          return notify("Loop starts at " + time(start));
        }
        if (now - start < 3000) return notify("Set B at least three seconds after A");
        // Leave room before the end, where the player would already switch tracks.
        end = state.durationMs > 0 ? Math.min(now, state.durationMs - 2000) : now;
        button.label = "Stop loop · " + time(start) + "–" + time(end);
        jumped = Date.now();
        player.seek(start);
      }
    });
    on("track", state => { if (start !== null && name(state) !== song) reset(); });
    on("progress", state => {
      if (end === null || !state.playing || state.positionMs < end) return;
      // The player can report the old position briefly after a jump.
      if (Date.now() - jumped < 1500) return;
      jumped = Date.now();
      player.seek(start);
    });
  }
});

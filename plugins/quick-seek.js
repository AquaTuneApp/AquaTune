// SPDX-License-Identifier: GPL-3.0-only
// Jump around long tracks and podcasts.
AquaTune.register({
  id: "quick-seek",
  setup({player, ui, notify}) {
    function jump(seconds) {
      ui.button({
        label: (seconds < 0 ? "−" : "+") + Math.abs(seconds) + " s",
        onClick({track, positionMs, durationMs}) {
          if (!track) return notify("Select a track first");
          const target = Math.max(0, positionMs + seconds * 1000);
          // Stay inside the track instead of skipping to the next one.
          player.seek(durationMs > 0 ? Math.min(target, Math.max(0, durationMs - 1000)) : target);
        }
      });
    }
    [-30, -10, 10, 30].forEach(jump);
    ui.button({
      label: "Restart track",
      onClick({track}) {
        if (!track) return notify("Select a track first");
        player.seek(0);
      }
    });
  }
});

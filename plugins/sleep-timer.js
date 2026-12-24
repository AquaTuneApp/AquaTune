// SPDX-License-Identifier: GPL-3.0-only
// Pause the music after a while or when the current track ends.
AquaTune.register({
  id: "sleep-timer",
  setup({player, ui, on, notify}) {
    const name = ({track}) => track ? track.title + "\n" + track.artist : null;
    let deadline = null, song = null, last = 0;

    function clear() {
      deadline = song = null;
      cancel.label = "Sleep timer off";
    }
    function stop() {
      clear();
      if (player.snapshot().playing) player.pause();
      notify("Good night");
    }
    function show() {
      if (deadline === null) return;
      const label = "Cancel · " + Math.max(1, Math.ceil((deadline - Date.now()) / 60000)) + " min left";
      if (cancel.label !== label) cancel.label = label;
    }
    for (const minutes of [15, 30, 60]) ui.button({
      label: "Sleep in " + minutes + " min",
      onClick() {
        song = null;
        deadline = Date.now() + minutes * 60000;
        show();
        notify("Music pauses in " + minutes + " minutes");
      }
    });
    ui.button({
      label: "Sleep after this track",
      onClick(state) {
        if (!state.track) return notify("Select a track first");
        deadline = null;
        song = name(state);
        last = state.positionMs;
        cancel.label = "Cancel · after this track";
        notify("Music pauses after " + state.track.title);
      }
    });
    const cancel = ui.button({
      label: "Sleep timer off",
      onClick() {
        if (deadline === null && song === null) return notify("No sleep timer is set");
        clear();
        notify("Sleep timer cancelled");
      }
    });
    on("track", state => { if (song !== null && name(state) !== song) stop(); });
    on("progress", state => {
      if (song === null) return;
      // With repeat enabled the same track starts over without a track event.
      const restarted = state.durationMs > 0 && last > state.durationMs - 5000 && state.positionMs < 5000;
      last = state.positionMs;
      if (restarted) stop();
    });
    const timer = setInterval(() => {
      if (deadline === null) return;
      if (Date.now() >= deadline) stop();
      else show();
    }, 1000);
    return () => clearInterval(timer);
  }
});

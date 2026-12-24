// SPDX-License-Identifier: GPL-3.0-only
// Switch shuffle and repeat and like the current track.
AquaTune.register({
  id: "player-modes",
  setup({player, supports, ui, on, notify}) {
    if (typeof player.setShuffle !== "function") {
      ui.button({label:"Update AquaTune", onClick:() => notify("This plugin needs a newer AquaTune version")});
      return;
    }
    const names = {off:"off", context:"all", track:"one"};
    const following = {off:"context", context:"track", track:"off"};
    const ready = feature => supports(feature) || (notify("This player does not support the action"), false);
    const shuffle = ui.button({
      label: "Shuffle",
      onClick: state => { if (ready("player.modes")) player.setShuffle(!state.shuffle); }
    });
    const repeat = ui.button({
      label: "Repeat",
      onClick: state => { if (ready("player.modes")) player.setRepeat(following[state.repeat]); }
    });
    const like = ui.button({
      label: "Like",
      onClick(state) {
        if (!state.track) return notify("Select a track first");
        if (ready("player.like")) player.setLiked(!state.liked);
      }
    });
    function set(button, text) { if (button.label !== text) button.label = text; }
    function show(state) {
      set(shuffle, state.shuffle === null ? "Shuffle" : "Shuffle · " + (state.shuffle ? "on" : "off"));
      set(repeat, state.repeat === null ? "Repeat" : "Repeat · " + names[state.repeat]);
      set(like, state.liked ? "Remove like" : "Like");
    }
    show(player.snapshot());
    // Modes have no event of their own, so follow the regular updates.
    const timer = setInterval(() => show(player.snapshot()), 1000);
    for (const event of ["track", "playback", "progress"]) on(event, show);
    return () => clearInterval(timer);
  }
});

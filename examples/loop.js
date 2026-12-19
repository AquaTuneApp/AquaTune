// SPDX-License-Identifier: GPL-3.0-only
// An original, local extension. Set two points, then click again to stop looping.
(() => {
  const {Player, Playbar, showNotification} = Spicetify;
  let start = null, end = null;
  const button = new Playbar.Button("Loop · set A", "repeat", () => {
    if (!Player.data?.item) return showNotification("Start a track first.");
    if (end !== null) return reset();
    const now = Player.getProgress();
    if (start === null) {
      start = now;
      button.active = true;
      button.label = "Loop · set B";
      showNotification("Start at " + Player.formatTime(now));
    } else if (now - start < 3000) {
      showNotification("Choose an end at least three seconds after A.");
    } else {
      end = now;
      button.label = "Stop loop · " + Player.formatTime(start) + " – " + Player.formatTime(end);
      Player.seek(start);
    }
  });
  function reset() {
    start = end = null;
    button.label = "Loop · set A";
    button.active = false;
  }
  Player.addEventListener("songchange", reset);
  Player.addEventListener("onprogress", () => {
    if (end !== null && Player.isPlaying() && Player.getProgress() >= end) Player.seek(start);
  });
})();

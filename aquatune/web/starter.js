/// <reference path="./aquatune.d.ts" />
AquaTune.register({
  id: "__PLUGIN_ID__",
  setup({player, ui, on, notify}) {
    const button = ui.button({
      label: "−10 с",
      onClick({track, positionMs}) {
        if (!track) return notify("Сначала выберите трек");
        const target = Math.max(0, positionMs - 10_000);
        player.seek(target);
        notify(track.title + " · " + Math.round(target / 1000) + " с");
      }
    });

    /** @param {AquaTune.State} state */
    function updateLabel({track}) {
      button.label = track ? "−10 с" : "Выберите трек";
    }
    updateLabel(player.snapshot());
    on("track", updateLabel);
  }
});

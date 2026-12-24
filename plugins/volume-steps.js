// SPDX-License-Identifier: GPL-3.0-only
// Show the exact volume, change it in small steps and keep a favorite level.
AquaTune.register({
  id: "volume-steps",
  setup({player, settings, ui, on, notify}) {
    const percent = ({volume}) => Math.round(volume * 100);
    function favorite() {
      const value = settings.get("favorite", 30);
      return Number.isInteger(value) && value >= 0 && value <= 100 ? value : 30;
    }
    for (const step of [-5, -1, 1, 5]) ui.button({
      label: "Volume " + (step < 0 ? "−" : "+") + Math.abs(step) + "%",
      onClick: state => player.setVolume(Math.min(100, Math.max(0, percent(state) + step)) / 100)
    });
    const go = ui.button({
      label: "Set volume to " + favorite() + "%",
      onClick: () => player.setVolume(favorite() / 100)
    });
    const save = ui.button({
      label: "Remember this volume",
      onClick(state) {
        settings.set("favorite", percent(state));
        go.label = "Set volume to " + favorite() + "%";
        notify("Favorite volume is " + favorite() + "%");
      }
    });
    function show(state) { save.label = "Remember " + percent(state) + "%"; }
    show(player.snapshot());
    on("volume", show);
  }
});

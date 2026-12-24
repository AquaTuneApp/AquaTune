// SPDX-License-Identifier: GPL-3.0-only
// Silence advertisements and hide the ad and sponsor panels.
AquaTune.register({
  id: "quiet-ads",
  setup({player, supports, settings, ui, on, notify}) {
    const dom = supports("dom");
    const PANELS = ["home-ads-container", "home-ad-card", "embedded-ad", "embedded-ad-carousel", "ad-companion-card",
      "canvas-ad-container", "standalone-video-ad-player", "video-player-ad-wrapper", "ads-video-player-npv",
      "survey-ad", "sponsored-recommendation-modal-trigger"];
    let enabled = settings.get("enabled", true) === true;
    let count = Number(settings.get("count", 0)) || 0;
    let quiet = false, since = 0, nudged = false, style;

    // Spotify marks its own player bar during an advertisement. MPRIS players only expose the URI.
    const isAd = ({track}) => /^spotify:ad:/.test(track?.uri || "") ||
      dom && !!document.querySelector('[data-testid="now-playing-bar"][data-testadtype="ad-type-ad"]');
    const label = () => "Quiet ads · " + (enabled ? "on" : "off");

    function panels() {
      if (!dom) return;
      if (enabled && !style) {
        style = document.createElement("style");
        style.textContent = PANELS.map(id => '[data-testid="' + id + '"]').join(",") + "{display:none!important}";
        document.head.append(style);
      } else if (!enabled && style) {
        style.remove();
        style = null;
      }
    }
    function setVolume(level) {
      try { player.setVolume(level); return true; } catch { return false; }
    }
    // The previous level is stored, so closing the player during an ad does not lose it.
    function restore(volume) {
      const saved = settings.get("restore");
      quiet = false;
      if (typeof saved !== "number") return;
      // Keep a level the listener picked while the ad was playing.
      if (volume > 0.02 || setVolume(saved)) settings.remove("restore");
    }
    function check(state) {
      const ad = enabled && isAd(state);
      if (!ad) {
        if (quiet || state.track && settings.get("restore") !== null) restore(state.volume);
        return;
      }
      if (!quiet) {
        if (state.volume > 0.02) {
          settings.set("restore", state.volume);
          if (!setVolume(0)) return settings.remove("restore");
        }
        quiet = true;
        nudged = false;
        since = Date.now();
        settings.set("count", ++count);
      } else if (!nudged && !state.playing && Date.now() - since < 3000 && settings.get("restore") !== null) {
        // Some versions stop an ad at zero volume. Continue it almost silently.
        nudged = true;
        if (setVolume(0.01)) player.play();
      }
    }
    const toggle = ui.button({
      label: label(),
      onClick(state) {
        enabled = !enabled;
        settings.set("enabled", enabled);
        toggle.label = label();
        panels();
        check(state);
        notify(enabled ? "Ads are silenced" + (count ? " · " + count + " so far" : "") : "Ads play normally");
      }
    });
    panels();
    for (const event of ["track", "playback", "progress", "volume"]) on(event, check);
    const timer = setInterval(() => check(player.snapshot()), 500);
    return () => {
      clearInterval(timer);
      if (quiet) restore(player.snapshot().volume);
      style?.remove();
    };
  }
});

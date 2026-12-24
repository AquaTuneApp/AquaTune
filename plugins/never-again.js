// SPDX-License-Identifier: GPL-3.0-only
// Skip tracks and artists you never want to hear again.
AquaTune.register({
  id: "never-again",
  setup({player, settings, ui, on, notify}) {
    const saved = settings.get("blocked", []);
    const blocked = Array.isArray(saved) ? saved : [];
    let recent = [], skipped = null, skippedAt = 0;

    function matches(rule, track) {
      if (rule.kind === "artist")
        return (", " + track.artist + ", ").includes(", " + rule.artist + ", ");
      if (rule.uri && track.uri) return rule.uri === track.uri;
      return rule.title === track.title && rule.artist === track.artist;
    }
    function check({track, playing}) {
      if (!track || !playing || !blocked.some(rule => matches(rule, track))) return;
      const now = Date.now(), song = track.title + "\n" + track.artist;
      // Track and playback events can both report the same song before the player moves on.
      if (song === skipped && now - skippedAt < 3000) return;
      skipped = song;
      skippedAt = now;
      recent = recent.filter(at => now - at < 60000);
      // A playlist can consist of blocked tracks only. Stop instead of skipping forever.
      if (recent.length >= 10) {
        recent = [];
        player.pause();
        return notify("Paused after skipping 10 blocked tracks", true);
      }
      recent.push(now);
      notify("Skipped " + track.title);
      player.next();
    }
    function save() {
      settings.set("blocked", blocked);
      undo.label = blocked.length ? "Unblock " + label(blocked[blocked.length - 1]) : "Nothing blocked";
    }
    const label = rule => rule.kind === "artist" ? rule.artist : rule.title;
    function add(kind, state) {
      const {track} = state;
      if (!track) return notify("Select a track first");
      if (kind === "artist" && !track.artist) return notify("Artist unavailable");
      const rule = kind === "artist" ? {kind, artist:track.artist} :
        {kind, title:track.title, artist:track.artist, uri:track.uri};
      if (!blocked.some(item => item.kind === kind && matches(item, track))) blocked.push(rule);
      // Settings share a small storage limit, so the oldest entries go first.
      if (blocked.length > 400) blocked.shift();
      save();
      skipped = track.title + "\n" + track.artist;
      skippedAt = Date.now();
      notify("Blocked " + label(rule));
      player.next();
    }
    ui.button({label:"Never play this track", onClick:state => add("track", state)});
    ui.button({label:"Never play this artist", onClick:state => add("artist", state)});
    const undo = ui.button({
      label: "Nothing blocked",
      onClick() {
        const rule = blocked.pop();
        if (!rule) return notify("Nothing is blocked");
        save();
        notify("Unblocked " + label(rule));
      }
    });
    if (blocked.length) undo.label = "Unblock " + label(blocked[blocked.length - 1]);
    on("track", check);
    on("playback", check);
    check(player.snapshot());
  }
});

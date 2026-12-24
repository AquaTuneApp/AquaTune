# AquaTune plugins

Twelve original plugins for the AquaTune API v1. They run in Spotify Desktop and, except for Aqua Lyrics, in Spotifast with the AquaTune adapter.

| Plugin | What it does |
| --- | --- |
| **Loop Section** | Repeats the part of a track between two points. |
| **Never Again** | Skips blocked tracks and artists. Pauses after 10 skips in a minute. |
| **Sleep Timer** | Pauses after 15, 30 or 60 minutes or when the track ends. |
| **Moments** | Saves up to 8 positions per track and jumps back to them. |
| **Quick Seek** | Jumps 10 or 30 seconds and restarts the track. |
| **Volume Steps** | Shows the exact volume, changes it by 1% or 5% and keeps a favorite level. |
| **Player Modes** | Switches shuffle and repeat and likes the current track. |
| **Listening Stats** | Shows listening time, top tracks and top artists. Data stays on your computer. |
| **Resume Long Tracks** | Continues tracks of 15 minutes or more where you stopped. |
| **Fresh Only** | Skips tracks heard in the last 24 hours. Off until you turn it on. |
| **Aqua Lyrics** | Shows synced lyrics on a full page and highlights words when their timing is known. Spotify Desktop only. |
| **Quiet Ads** | Turns the volume down during advertisements, restores it afterwards and hides ad panels. |

Player Modes needs AquaTune 0.2.0 or newer.

Aqua Lyrics sends the title, artist and length of the current track to [LRCLIB](https://lrclib.net) while its page is open. Open it with the button beside Spotify's own lyrics button. Click a line to jump to it.

Quiet Ads does not skip or remove advertisements. They play silently for their normal length.

```sh
aquatune install AquaTuneApp/AquaTune --name "Sleep Timer" --enable
```

From a source checkout use `aquatune install . --name "Sleep Timer" --enable`. In Spotify the buttons are in the AquaTune menu. In Spotifast open **Marketplace → Installed**. On Linux `aquatune companion` runs them with other MPRIS players.

The plugins were written from short public descriptions of common player features. Source code of other extensions was not used. The license is GPL-3.0-only.

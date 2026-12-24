<p align="center"><img src="packaging/aquatune.svg" width="96" alt="AquaTune"></p>

# AquaTune

Plugins, themes and synced lyrics for Spotify Desktop on **Windows** and **Linux**. One command installs everything, including a Marketplace inside the player. You do not need Spicetify.

<p align="center"><img src="docs/images/lyrics.png" width="760" alt="Aqua Lyrics showing large synced lyrics over the album colors"></p>

## Install

**1. Quit Spotify completely**, including its tray icon.

**2. Run one command.**

Windows x64, in PowerShell:

```powershell
iwr -useb https://raw.githubusercontent.com/AquaTuneApp/AquaTune/main/install.ps1 | iex
```

Linux x86-64, in a terminal:

```sh
curl -fsSL https://raw.githubusercontent.com/AquaTuneApp/AquaTune/main/install.sh | sh
```

**3. Open Spotify** and click **Marketplace** next to Home.

You can read the [PowerShell script](install.ps1) or [shell script](install.sh) first. Both check the download against a fixed SHA-256 digest. Installers for offline use are on the [release page](https://github.com/AquaTuneApp/AquaTune/releases/tag/v0.2.0-preview.1).

**No Marketplace button?** On Linux, Spotify from a system package has to be copied to your home folder first. The [installation guide](docs/install.md) has the commands, and explains updates and removal.

## Add plugins

In Marketplace, type `AquaTuneApp/AquaTune` in the search box and press Enter. Choose **Download** next to a plugin and follow the prompts.

<p align="center"><img src="docs/images/marketplace.png" width="560" alt="Marketplace listing the AquaTune plugins with Download buttons"></p>

| Plugin | What it does |
| --- | --- |
| **Aqua Lyrics** | Full-page synced lyrics. The button is beside Spotify's own lyrics button |
| **Quiet Ads** | Silences advertisements and hides ad panels. Ads are not skipped |
| **Sleep Timer** | Pauses after 15, 30 or 60 minutes or at the end of the track |
| **Never Again** | Skips tracks and artists you block |
| **Loop Section** | Repeats a part of a track |

There are [seven more](plugins/README.md). From a terminal, quit Spotify and run:

```sh
aquatune install AquaTuneApp/AquaTune --name "Aqua Lyrics" --enable
aquatune apply spotify
```

Marketplace also finds themes and extensions made for Spicetify. Many work, but not all of them. Review third-party code before you enable it.

## Good to know

- This is a preview. The [compatibility report](docs/compatibility.md) lists what has been tested. Playback on a real Windows computer has not been tested yet.
- Your original Spotify files are saved before the first change. `aquatune restore spotify` puts them back.
- AquaTune also installs **Spotifast (AquaTune)**, a light native player with the same Marketplace.
- Found a problem? [Open an issue](https://github.com/AquaTuneApp/AquaTune/issues) and include the output of `aquatune status`.

## Supported players

| Feature | Spotify Desktop | Spotifast with the AquaTune adapter |
| --- | --- | --- |
| Marketplace | Next to Home, in the main view | Next to Home, in the native player |
| AquaTune v1 plugins | Buttons, events, playback, settings and pages | Buttons, events, playback and settings in QuickJS |
| Community extensions | A subset of the Spicetify API with React 18 | Commands and events for compatible scripts |
| Themes | Palette and web CSS | Native palette |

## Other players on Linux

The companion runs your enabled AquaTune plugins with any player that supports the MPRIS desktop standard. Swiftify and the unmodified Spotify client implement it. Player files stay unchanged.

```sh
aquatune install AquaTuneApp/AquaTune --name "Sleep Timer" --enable
aquatune companion --list
aquatune companion --player swiftify
```

Type the number of a control to use it. Themes, Marketplace pages and likes are unavailable in the companion because MPRIS does not provide them. It needs `busctl` from systemd and was tested against a simulated player. See the [bundled plugins](plugins/README.md).

## Write one plugin for both players

```sh
aquatune tutorial
aquatune create extension ./rewind-ten
aquatune check ./rewind-ten
aquatune test ./rewind-ten --press 1
```

See the [tutorial](docs/plugin-tutorial.md), [API and theme guide](docs/development.md), [independent implementation record](docs/clean-room.md) and [roadmap](docs/roadmap.md). The [website](https://aquatuneapp.github.io/) ([source](site/)) includes an interactive demo that runs without an account or audio.

## License

AquaTune is licensed under the [GNU GPL version 3 only](LICENSE). The owner supplied the project icon. Third-party components retain their licenses. See the [source and attribution guide](docs/sources.md). This source tree excludes Spotify assets, Spicetify implementation code, third-party extensions and user profiles.

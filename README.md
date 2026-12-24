<p align="center"><img src="packaging/aquatune.svg" width="96" alt="AquaTune"></p>

# AquaTune

Customize Spotify Desktop and Spotifast with one CLI, an in-player Marketplace and a shared plugin API. This is a preview release for Windows x64 and Linux. AquaTune runs independently of Spicetify.

| Feature | Spotify Desktop | Spotifast with the AquaTune adapter |
| --- | --- | --- |
| Marketplace | Next to Home, in the main view | Next to Home, in the native player |
| AquaTune v1 plugins | Buttons, events, playback, settings and pages | Buttons, events, playback and settings in QuickJS |
| Community extensions | A subset of the Spicetify API with React 18 | Commands and events for compatible scripts |
| Themes | Palette and web CSS | Native palette |

The [compatibility report](docs/compatibility.md) describes which features have been tested. Some extensions require private Spotify APIs, a browser DOM or permission from another service. Spicy Lyrics playback and full compatibility with the community catalog remain unverified.

## Install the preview

[Website](https://aquatuneapp.github.io/#install) · [Preview downloads and checksums](https://github.com/AquaTuneApp/AquaTune/releases/tag/v0.2.0-preview.1)

Review the [PowerShell script](install.ps1) or [shell script](install.sh) before running a command. Each downloads the matching preview and verifies its SHA-256 digest. You can also use the installers directly.

Marketplace ships inside AquaTune on both platforms. Quit Spotify Desktop before installing if you want automatic activation. Your original UI is saved before the first change. A running Spotify session stays open and you can finish activation later with `aquatune setup`.

### Windows x64

Run in PowerShell 5.1 or newer.

```powershell
iwr -useb https://raw.githubusercontent.com/AquaTuneApp/AquaTune/main/install.ps1 | iex
```

For offline setup, double-click `AquaTune-Setup-0.2.0-x64.exe` or extract the setup ZIP and run `.\Install-AquaTune.ps1` in PowerShell. The [Windows guide](docs/windows.md) covers the installer, portable package and cross-build. Python and QuickJS are bundled.

### Linux x86-64

Run in a terminal.

```sh
curl -fsSL https://raw.githubusercontent.com/AquaTuneApp/AquaTune/main/install.sh | sh
```

For offline setup, run `sh install-aquatune.sh` in the directory containing the generated offline installer. Use `sh install-aquatune.sh --check` to verify the payload first. This preview needs Python 3.10+, glibc 2.39+, ALSA and PipeWire libraries. It installs QuickJS and the adapted player under `~/.local/share/aquatune/desktop`. Existing Spotifast executables stay in place. Open **Spotifast (AquaTune)** from your desktop menu. Put `~/.local/bin` on PATH to use the CLI.

### Build from source on Linux

The first build fetches pinned frontend dependencies. For the full native build, install Spotifast's upstream Rust and system build dependencies.

```sh
git clone --depth 1 --branch v0.18.0 https://github.com/crmne/spotifast.git ../spotifast-0.18.0
python3 build.py
integrations/spotifast/build.sh ../spotifast-0.18.0 linux
python3 packaging/linux/build.py
sh dist/install-aquatune.sh
```

The preview omits the optional MilkDrop and Soloist visualizers on both platforms. The optional web extension host needs PyGObject, GTK 4 and WebKitGTK 6.

## First launch

Open Spotify Desktop once and quit it fully before applying changes. Use a private, writable installation owned by your user. AquaTune looks in ~/.local/share/spotify and the user configuration directory on Linux, and in %APPDATA% and %LOCALAPPDATA% on Windows. Shared or already customized clients are unsupported. Start the bundled Spotifast build to use its Marketplace. After its first launch, close it and run `aquatune apply spotifast` to set the shared palette.

```sh
aquatune status
aquatune setup
```

Reopen the player and choose **Marketplace** next to **Home**. Download a package, review its source and choose to apply it or keep browsing. Enabled scripts can access their host environment. Review third-party code before enabling it.

## CLI

```sh
aquatune --help
aquatune market search "seek song"
aquatune market show Tetrax-10/Spicetify-Extensions
aquatune install Tetrax-10/Spicetify-Extensions --name "Seek Song"
aquatune list
aquatune enable seek-song
aquatune theme lagoon
aquatune apply spotify
```

`aquatune import` reads a local Spicetify profile and leaves imported scripts disabled. `aquatune open` opens Marketplace in the adapted Spotifast client.

Spotify stores in-player downloads locally. The CLI exports your shared packages, including disabled scripts, into the private client when you apply. Spotify remembers decisions for the reviewed source and file hashes. Review older name-only approvals again. Spotifast installs a theme after you confirm the restart. If the player must exit before its settings can change, the download remains available until the change succeeds.

AquaTune stores profiles and original files in `%APPDATA%\aquatune` on Windows and `$XDG_CONFIG_HOME/aquatune` or `~/.config/aquatune` on Linux. Use `aquatune restore spotify` to restore Spotify's original UI or `aquatune restore spotifast` to restore its palette. The native page is compiled into the adapted player. After a Spotify update, run `aquatune backup spotify --refresh` only after verifying the new client is clean. Then run `aquatune apply spotify`. Preserve any manually edited files first.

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

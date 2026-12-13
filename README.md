<p align="center"><img src="packaging/aquatune.svg" width="96" alt="AquaTune"></p>

# AquaTune

Customize Spotify Desktop and Spotifast with one CLI, an in-player Marketplace and a shared plugin API. This is a private development build for Windows x64 and Linux. AquaTune runs independently of Spicetify.

| Feature | Spotify Desktop | Spotifast with the AquaTune adapter |
| --- | --- | --- |
| Marketplace | Next to Home, in the main view | Next to Home, in the native player |
| AquaTune v1 plugins | Buttons, events, playback, settings and pages | Buttons, events, playback and settings in QuickJS |
| Community extensions | A subset of the Spicetify API with React 18 | Commands and events for compatible scripts |
| Themes | Palette and web CSS | Native palette |

The [compatibility report](docs/compatibility.md) describes which features have been tested. Some extensions require private Spotify APIs, a browser DOM or permission from another service. Spicy Lyrics playback and full compatibility with the community catalog remain unverified.

## Windows x64

Run `AquaTune-Setup-0.1.0-x64.exe`, then open a new PowerShell window and run `aquatune status`. The [Windows guide](docs/windows.md) covers installation, portable use and building from source. The preview includes the CLI, embedded Python, QuickJS and a separate Spotifast build. Install Spotify Desktop separately if you use it.

## Linux

Use Python 3.10 or later and put `~/.local/bin` on PATH. The first build fetches pinned frontend dependencies.

```sh
python3 build.py
./dist/aquatune-0.1.0.pyz --version
packaging/install.sh
```

For the native Spotifast integration install the upstream Rust and system build dependencies, then run the following commands. The installer preserves a different existing user executable. The optional web extension host needs PyGObject, GTK 4 and WebKitGTK 6.

```sh
git clone --depth 1 --branch v0.18.0 https://github.com/crmne/spotifast.git ../spotifast-0.18.0
packaging/install.sh --spotifast ../spotifast-0.18.0
```

## First launch

Open Spotify Desktop once and quit it fully before applying changes. Use a writable installation. Start the bundled Spotifast build to use its Marketplace. After its first launch, close it and run `aquatune apply spotifast` to set the shared palette.

```sh
aquatune status
aquatune apply spotify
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

`aquatune import` reads a local Spicetify profile and leaves imported scripts disabled. `aquatune open` opens Marketplace in the adapted Spotifast client. `aquatune run` starts an optional local browser panel for development.

AquaTune stores profiles and original files in `%APPDATA%\aquatune` on Windows and `$XDG_CONFIG_HOME/aquatune` or `~/.config/aquatune` on Linux. Use `aquatune restore spotify` to restore Spotify's original UI or `aquatune restore spotifast` to restore its palette. The native page is compiled into the adapted player. After a Spotify update, run `aquatune backup spotify --refresh` only after verifying the new client is clean.

## Write one plugin for both players

```sh
aquatune tutorial
aquatune create extension ./rewind-ten
aquatune check ./rewind-ten
aquatune test ./rewind-ten --press 1
```

See the [tutorial](docs/plugin-tutorial.md), [API and theme guide](docs/development.md), [independent implementation record](docs/clean-room.md) and [roadmap](docs/roadmap.md). The [website](https://aquatuneapp.github.io/) ([source](site/)) includes an interactive demo that runs without an account or audio.

## License

AquaTune is licensed under the [GNU GPL version 3 only](LICENSE). The owner supplied the project icon. Third-party components retain their licenses. This source tree excludes Spotify assets, Spicetify implementation code, third-party extensions and user profiles.

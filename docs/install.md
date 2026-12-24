# Installation guide

The [README](../README.md#install) has the one-line commands. This page covers everything else.

## Requirements

- **Windows x64** with PowerShell 5.1 or newer. Python is included.
- **Linux x86-64** with Python 3.10+, glibc 2.39+, ALSA and PipeWire libraries.
- Spotify Desktop from spotify.com. The Microsoft Store, Flatpak and Snap versions are not supported because their files are read-only.

Open Spotify once after installing it, then quit it before you run AquaTune.

## Linux: Spotify from a system package

AquaTune changes only a copy of Spotify that belongs to your user, in `~/.local/share/spotify`. The Debian package and the AUR package install Spotify for the whole system. Make your own copy once. Skip this if `~/.local/share/spotify` already exists.

```sh
src=/usr/share/spotify            # Debian and Ubuntu
[ -d "$src" ] || src=/opt/spotify # Arch and others
cp -r "$src" ~/.local/share/spotify
chmod -R go-w ~/.local/share/spotify
~/.local/bin/aquatune setup
```

Then make the Spotify entry in your application menu open this copy:

```sh
mkdir -p ~/.local/share/applications
sed -e "s|^Exec=spotify|Exec=$HOME/.local/share/spotify/spotify|" -e "/^TryExec=/d" \
  ~/.local/share/spotify/spotify.desktop > ~/.local/share/applications/spotify.desktop
```

Your system package stays unchanged. System updates do not reach the copy, so repeat these steps when you want a newer Spotify. Run `aquatune restore spotify` and delete the old copy first.

## Command not found

On Linux add `~/.local/bin` to your PATH, or run `~/.local/bin/aquatune`. On Windows open a new PowerShell window after installing.

## Marketplace does not appear

1. Quit Spotify completely, including its tray icon.
2. Run `aquatune status` to see which players were found.
3. Run `aquatune setup` and open Spotify again.

## Update

Quit Spotify and run the install command again. Your plugins and settings stay. To update one plugin, add `--replace` to its install command and run `aquatune apply spotify`.

After Spotify updates itself, make sure the new client is unmodified. Then run `aquatune backup spotify --refresh` and `aquatune apply spotify`.

## Remove

Quit the players and restore Spotify first:

```sh
aquatune restore spotify
```

If you changed Spotifast with `aquatune apply spotifast`, run `aquatune restore spotifast` too.

On Windows, uninstall AquaTune from Windows Settings. On Linux, delete its files:

```sh
rm -r ~/.local/share/aquatune/desktop
rm ~/.local/bin/aquatune
rm ~/.local/share/applications/aquatune.desktop ~/.local/share/applications/aquatune-spotifast.desktop
```

Your plugins and settings remain in `~/.config/aquatune` on Linux and `%APPDATA%\aquatune` on Windows.

## Offline installation

Download the installer from the [release page](https://github.com/AquaTuneApp/AquaTune/releases/tag/v0.2.0-preview.1).

- **Windows:** open `AquaTune-Setup-0.2.0-x64.exe`. The installer is unsigned, so Windows may show a warning. The [Windows guide](windows.md) also covers the portable version.
- **Linux:** run `sh install-aquatune.sh`. Add `--check` to verify the file without installing it.

## Command line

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

## Build from source on Linux

The first build fetches pinned frontend dependencies. For the full native build, install Spotifast's upstream Rust and system build dependencies.

```sh
git clone --depth 1 --branch v0.18.0 https://github.com/crmne/spotifast.git ../spotifast-0.18.0
python3 build.py
integrations/spotifast/build.sh ../spotifast-0.18.0 linux
python3 packaging/linux/build.py
sh dist/install-aquatune.sh
```

The preview omits the optional MilkDrop and Soloist visualizers on both platforms. The optional web extension host needs PyGObject, GTK 4 and WebKitGTK 6.

# AquaTune for Windows x64

This local preview targets 64-bit Windows 10 and 11. It includes the AquaTune CLI, an embedded Python runtime, QuickJS and Spotifast 0.18.0 with an in-player Marketplace. Spotify Desktop is a separate download. No global Python installation, administrator session or Spicetify installation is required.

## Install

1. Close any running copy of the AquaTune Spotifast build before installing or upgrading. Double-click `AquaTune-Setup-0.1.0-x64.exe`. This development build is unsigned. Only run a build you trust.
2. If you use Spotify Desktop, launch it once, quit it fully and select **Apply AquaTune to Spotify Desktop now** in the installer. The CLI saves the original interface automatically. Leave this unchecked to set up Spotify later.
3. Open a new PowerShell window and run `aquatune status`. The installer adds the application directory to your user PATH. You can also use **Start → AquaTune → AquaTune CLI**.
4. For Spotifast, use **Start → AquaTune → Spotifast**. Open **Marketplace** beside **Home**. To apply a shared color palette, quit Spotifast including its tray icon after the first launch, then run `aquatune apply spotifast`.

For a silent per-user install run this from the directory containing the installer.

```powershell
Start-Process .\AquaTune-Setup-0.1.0-x64.exe -ArgumentList /S -Wait
```

A silent install leaves Spotify unchanged. To enable the Spotify integration later, close Spotify, run `aquatune apply spotify` and reopen Spotify. Use a writable desktop installation. Microsoft Store packages and managed devices are unverified. To specify a different writable location, run `aquatune --spotify-path "D:\Apps\Spotify" apply spotify`.

## Try the CLI

```powershell
aquatune --version
aquatune status
aquatune tutorial
aquatune create extension .\rewind-ten
aquatune check .\rewind-ten
aquatune test .\rewind-ten --press 1
```

The last command uses a demo track at 35 seconds and should seek to 25 seconds. To run your plugin with music, use `aquatune install .\rewind-ten --enable` and follow the [shared tutorial](plugin-tutorial.md).

## Files and removal

- The installer writes to `%LOCALAPPDATA%\Programs\AquaTune`. The portable ZIP also works without an installer. Extract the entire folder and run `.\aquatune.exe status` there. Both variants use the same per-user profile.
- AquaTune stores packages and backups in `%APPDATA%\aquatune`. Spotifast normally stores its own settings in `%APPDATA%\paolino\spotifast\config`. For a separate portable player, pass `--spotifast-config` with its `spotifast-data\config` directory.
- To remove client changes, close the players and run `aquatune restore spotify` or `aquatune restore spotifast` for the clients you modified. Then uninstall AquaTune from Windows Settings. Uninstalling preserves the profile and backups.
- The optional GTK web extension host is Linux-only. Windows uses the native engine for supported Spotifast plugins. MilkDrop and Soloist visualizers are omitted from this cross-build. Real Windows playback still needs verification.

## Build from Linux

Use Python 3.11+, Git, the Rust toolchain required by Spotifast, MinGW-w64 with GCC and windres, and NSIS 3.11 with the amd64 Unicode target. The first build downloads pinned dependencies and checks their hashes.

```sh
git clone --depth 1 --branch v0.18.0 https://github.com/crmne/spotifast.git ../spotifast-0.18.0
rustup target add x86_64-pc-windows-gnu
integrations/spotifast/build.sh ../spotifast-0.18.0 windows
python3 packaging/windows/build.py
```

The output is in `dist`. Keep the supplied Python, QuickJS and Spotifast license files with the runtime. The AquaTune launcher and integration sources are licensed under GPL-3.0-only.

The builder uses the [CPython 3.14.10 embeddable package](https://www.python.org/downloads/release/python-31410/) and the [QuickJS-NG 0.18.0.2 Windows wheel](https://pypi.org/project/quickjs-ng/0.18.0.2/). It loads the interpreter from the private runtime directory. A `._pth` file limits module discovery to the bundled runtime and AquaTune package.

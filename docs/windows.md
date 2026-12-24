# AquaTune for Windows x64

This preview targets 64-bit Windows 10 and 11. It includes the AquaTune CLI, an embedded Python runtime, QuickJS and Spotifast 0.18.0 with an in-player Marketplace. Spotify Desktop is a separate download. No global Python installation, administrator session or Spicetify installation is required.

## Install

You can [review the download script](../install.ps1) and run it in Windows PowerShell 5.1 or PowerShell 7.

```powershell
iwr -useb https://raw.githubusercontent.com/AquaTuneApp/AquaTune/main/install.ps1 | iex
```

The command downloads the preview EXE and verifies its SHA-256 before starting installation. For a manual or offline install, use the [release files](https://github.com/AquaTuneApp/AquaTune/releases/tag/v0.2.0-preview.1).

Quit Spotify and any previously installed AquaTune Spotifast build. Double-click `AquaTune-Setup-0.2.0-x64.exe`. The installer stores the original Spotify interface and applies AquaTune with Marketplace to a detected, closed installation. This preview build is unsigned. Run only a package you trust.

For offline PowerShell use, extract `AquaTune-Setup-0.2.0-x64.zip` and keep both files together. From the extracted directory run the following command.

```powershell
.\Install-AquaTune.ps1
```

The script verifies the companion installer against its SHA-256 digest, installs it for your user and updates PATH in the current PowerShell session. Use `.\Install-AquaTune.ps1 -CheckOnly` to check the file without installing it. If local policy restricts scripts, use the EXE directly. Both methods install the same components.

- Open **Start → AquaTune → Spotifast** and choose **Marketplace** beside **Home**. To select the shared color palette, quit Spotifast including the tray icon after first launch and run `aquatune apply spotifast`.
- If Spotify was missing or running, launch it once, quit it fully and run `aquatune setup`. Use a private, writable desktop installation owned by your Windows user. Setup checks %APPDATA% and %LOCALAPPDATA% and skips shared installation locations. Microsoft Store packages and managed devices are unverified. For a private custom location run `aquatune --spotify-path "D:\Apps\Spotify" setup`.
- For silent per-user setup without PowerShell use `AquaTune-Setup-0.2.0-x64.exe /S`. Exit code 3 means the bundle installed but Spotify activation failed. Run `aquatune setup` to see the error. An open or missing client defers activation successfully. Open a new terminal afterward or use **Start → AquaTune → AquaTune CLI**.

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

- The installer writes to `%LOCALAPPDATA%\Programs\AquaTune`. It adds only the `bin` directory containing `aquatune.cmd` to your user PATH. Your existing `spotifast` command keeps pointing to your own installation.
- To use the portable `AquaTune-0.2.0-windows-x64.zip`, extract the entire folder and run `.\aquatune.exe status` there. Both variants use the same per-user profile. Setup checks the destination and shortcuts before copying. Move any conflicting files you own to a safe location before retrying.
- AquaTune stores packages and backups in `%APPDATA%\aquatune`. Spotifast normally stores its own settings in `%APPDATA%\paolino\spotifast\config`. For a separate portable player, pass `--spotifast-config` with its `spotifast-data\config` directory.
- To remove client changes, close the players and run `aquatune restore spotify` or `aquatune restore spotifast` for the clients you modified. Then uninstall AquaTune from Windows Settings. If a file is in use, close the player and any AquaTune processes before retrying. Uninstalling preserves the profile and backups.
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

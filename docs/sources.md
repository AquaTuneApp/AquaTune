# Sources for the 0.1.0 preview

The [preview release](https://github.com/AquaTuneApp/AquaTune/releases/tag/v0.1.0-preview.1) includes the AquaTune source ZIP and a separate dependency archive. AquaTune's original CLI, scripts, SDK and integration code are under [GPL-3.0-only](../LICENSE). Third-party projects retain their licenses.

## Building the adapters

Start with the tagged AquaTune source. Follow the [Linux build](../README.md#build-from-source-on-linux) or [Windows build](windows.md#build-from-linux). The native build script checks the upstream revision, extracts the original tree with Git, applies the [integration patch](../integrations/spotifast/0.18.0.patch), adds the [Rust view](../integrations/spotifast/aquatune.rs) and uses Cargo's locked dependency versions.

- The player is based on [Spotifast v0.18.0](https://github.com/crmne/spotifast/tree/fbda30df6d7420b8bb07d1541c69455cc2005bdd) under the [MIT license](../integrations/spotifast/LICENSE.upstream). AquaTune adds the Marketplace interface and communication with its own CLI. These builds are independent of the Spotifast release channel.
- The dependency archive contains the unmodified Spotifast snapshot, the Git dependencies, and crate sources for both preview builds. A `.crate` file is a gzip-compressed tar archive. Match its checksum to the upstream `Cargo.lock`. The normal build commands fetch these versions with Git and Cargo.
- Each installer includes `LICENSE.spotifast` and `spotifast-notices` with font and icon notices, Rust dependency credits and individual source URLs. Both preview builds use `--no-default-features`. The Linux installer uses the system Python, PipeWire, ALSA and glibc.
- The builders used Rust 1.98 with a GNU Linux target and a MinGW-w64 Windows target. The preview used Cargo release overrides `CARGO_PROFILE_RELEASE_LTO=false`, `CARGO_PROFILE_RELEASE_CODEGEN_UNITS=64` and `CARGO_PROFILE_RELEASE_OPT_LEVEL=1`. The Windows installer uses NSIS 3.11.

## Runtime components

- [React and React DOM 18.3.1](https://github.com/facebook/react/tree/v18.3.1) supply the browser runtime. The [vendor script](../vendor.py) verifies the npm archives and includes the MIT notices in the CLI archive under `licenses/`.
- [QuickJS-NG 0.18.0.2 Python bindings](https://pypi.org/project/quickjs-ng/0.18.0.2/) provide the native plugin runtime. The dependency archive contains the source distribution. The installers include its license with the wheel contents.
- The Windows runtime includes [CPython 3.14.10](https://www.python.org/downloads/release/python-31410/). Its license and third-party notices are in `runtime/LICENSE.txt`. The [Windows builder](../packaging/windows/build.py) pins the embeddable distribution and wheel by URL and SHA-256.
- AquaTune's artwork was supplied by the project owner. Spotify Desktop and third-party Marketplace plugins are obtained separately. The preview includes no Spotify application files, Spicetify installation or user profiles.

The online installers at the repository root pin the exact hashes of the published preview files. Locally rebuilt archives can differ. Run a local build using its offline installer. Keep the original backup for each client if you plan to restore its interface.

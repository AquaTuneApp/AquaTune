# Independent implementation record

## Behavioural specification, 2026-12-13

AquaTune starts from the empty project at `94ee349` with its existing GPLv3
license. The inputs below describe observable interfaces. The implementation
must be original. Keep the Spicetify implementation, client assets, third-party plugins, credentials and user settings outside the distributed source and the AquaTune archive.

1. Discover the same GitHub repositories as the community marketplace via
   public topics. Accept a root manifest containing one item or an array.
   Resolve the selected item's optional branch, main JS path or usercss and
   schemes paths. Install only the selected files. Keep origin, revision and
   content hashes. Require an explicit trust decision before running scripts.
2. Accept an existing extension as a JS file, a Spicetify directory or a
   repository. Each enabled extension sees the documented parts of the
   Spicetify global. A change of track emits songchange, a pause/resume emits
   onplaypause and player actions reach the selected client. Report gaps.
3. Translate a named color.ini section to native Spotifast palette roles and
   CSS variables for Spotify. User CSS is web-only. Preserve unrelated
   settings. Reapplication must be repeatable and restoration must be safe
   after a client upgrade.
4. For Spotify Desktop use the local UI's HTML entry point and visible
   playback controls. Build the API independently of Spicetify. For Spotifast
   run the JS surface in a companion, use its public CLI, and let Spotifast
   render its own native theme. No Spotify account credentials are needed
   by AquaTune.

## Inputs and boundaries

- [Feature overview](https://github.com/spicetify/) and public
  [commands](https://spicetify.app/docs/cli/commands),
  [theme format](https://spicetify.app/docs/development/themes),
  [extension API](https://spicetify.app/docs/development/api-wrapper/),
  [playbar controls](https://spicetify.app/docs/development/api-wrapper/classes/playbar/),
  [topbar controls](https://spicetify.app/docs/development/api-wrapper/classes/topbar/),
  [keyboard](https://spicetify.app/docs/development/api-wrapper/methods/keyboard/),
  [player API](https://spicetify.app/docs/development/api-wrapper/methods/player).
- [Marketplace publishing contract](https://github.com/spicetify/marketplace/wiki/Publishing-to-Marketplace)
  for topics, field names, relative paths, arrays and branches.
- [Spotifast settings and files](https://spotifast.rocks/settings-and-files/),
  [usage](https://spotifast.rocks/using-spotifast/), Spotifast 0.18.0 CLI
  help, file formats and isolated command responses.
- [Spotify Linux package](https://www.spotify.com/us/download/linux/)
  1.3.4.258.gc60b10b0946a. Container listing, HTML insertion points and
  normal browser interfaces only. The original package stays local.

## Work performed and limitations

AquaTune uses a documentation-led independent implementation. It was not
a formal two-team clean-room process. The same implementer designed the
adapter and observed behavior. Independent reviews compared public API
contracts, the local implementation and the MIT Spotifast interfaces.
The Spicetify CLI and Marketplace implementation source was not used as a
reference or copied into the product. A prebuilt CLI was tested in a
temporary client tree while evaluating dependencies. That tree was removed.
The final installer and runtime neither fetch nor run Spicetify.

The native adapter is intentionally separate. Its integration points were
selected from the MIT-licensed [Spotifast v0.18.0](https://github.com/crmne/spotifast/tree/v0.18.0)
source, commit fbda30df6d7420b8bb07d1541c69455cc2005bdd. The patch includes
a few original context expressions. The upstream notice is preserved in
[integrations/spotifast/LICENSE.upstream](../integrations/spotifast/LICENSE.upstream).
The Rust adapter itself was written for AquaTune.

[Zword 0.2.2](https://github.com/sai2fast/zword/releases/tag/v0.2.2) was used
for a bounded comparison of public command and menu strings in the stock
Spotifast executable and an intermediate native build. The reference index
was partial. No code was reconstructed from these binaries. The final
native integration was tested separately through the desktop UI.

Two externally distributed Spicy Lyrics loader files were inspected for
module loading and API requirements. Static analysis used REA 6.10.1.
Dynamic tests used browser and WebKit fixtures and an actual Spotify Desktop
installation. Static dependency checks do not cover subsequent remote code.
The extension is not part of AquaTune. See [the compatibility record](compatibility.md)
for its upstream terms and known constraints.

React and React DOM are independent web dependencies under MIT. The build
verifies pinned npm archives and packages their license notices. The icon
was supplied by the project owner. Before a public release, check the rights
to the artwork, bundled assets, and the separate native client. No trademark
endorsement or legal certification is implied.

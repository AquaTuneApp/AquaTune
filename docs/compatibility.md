# Compatibility report

## What a working package must do

The initial checks on 13 December 2026 used the public [Marketplace description](https://spicetify.app/docs/customization/marketplace), [manifest guide](https://github.com/spicetify/marketplace/wiki/Publishing-to-Marketplace), [extension API](https://spicetify.app/docs/development/api-wrapper/) and [theme format](https://spicetify.app/docs/development/themes). The interface and fixtures were developed independently. Track download, execution and successful behavior separately.

| Area | Acceptance criteria |
| --- | --- |
| Navigation | Marketplace appears beside Home and fills the center view. Playback and navigation stay available. Home and Back return to music in the same window. |
| Search | Separate themes and extensions. Accept names and owner/repo. Let users choose entries in a shared manifest. |
| Download | Show a dedicated button, source, hash and a trust warning. Keep scripts inactive until confirmed. Preserve the query and download while browsing. Distinguish identically named files from different authors. |
| Activation | Confirm before reloading Spotify's interface or restarting Spotifast. Disabling preserves the package. Removing it leaves the account untouched. |
| [Player](https://spicetify.app/docs/development/api-wrapper/methods/player) | Test empty state, pause, track change, progress and seek. Check milliseconds and relative positions. |
| [Keyboard](https://spicetify.app/docs/development/api-wrapper/methods/keyboard) | Test string and object shortcuts, rebinding and removal. Check native command buttons and physical shortcuts separately. |
| Themes | Parse RGB, short and long hex and comments. Ensure switching removes old CSS. Verify the native palette separately from browser styling. |
| Browser modules | Exercise imports, React, callbacks and player communication. A hash for the loader does not cover future remote dependencies. |
| Services | Verify each API dependency, including authorization, network access, GraphQL, queues and service permissions. |

## Catalog sample

The review covered the first 20 results by stars in each of the GitHub topics `spicetify-extensions` and `spicetify-themes`. It excluded CLI and Marketplace implementations and inspected up to two entries per manifest.

The extension sample contained 15 manifests and 23 entries. Of the 22 directly available files, 11 referenced React, eight ContextMenu, eight Platform and seven CosmosAsync. Three used dynamic imports. Static matches can miss dependencies and cannot establish successful execution.

The theme sample contained 18 manifests and 25 entries, two of which were extensions. Seven entries referenced external URLs. The initial parser handled 13 of 16 sampled palettes. Fluent uses a trailing semicolon after a hex value. Two Comfy variations depend on Xresources. Thirteen theme entries declared additional files. Accepting colors alone should never enable their code.

## Spicy Lyrics

The package under test is [Spikerko/spicy-lyrics](https://github.com/Spikerko/spicy-lyrics) at `710ce3fdce6954acb14423b613cbd900e567ecf8`. Its 108-byte loader has SHA-256 `dd158d80c419d19e1dd8a94b47ab59a5eafe4f236bbed88269520fdb1eeeb1da`. Beautiful Lyrics is a separate package. The loader imports a second stage that expects React, ReactDOM and ReactDOMServer. Version 6.6.10 reached its consent screen in a Chromium fixture. The tester left consent to the account owner.

The installed Linux Spotify Desktop displayed the original wand button. The plugin requested Session and AuthorizationAPI, which are unavailable in AquaTune. Verification still requires lyrics delivery, timed highlighting, seeking and switching tracks.

In WebKit under AquaTune's origin the service allowed browser access only from `https://xpui.app.spotify.com`. The [service terms](https://github.com/Spikerko/spicy-lyrics/blob/main/docs/terms.md) describe third-party restrictions. The authors also have an [invitation-based developer API](https://developers.spicylyrics.org/). The [privacy notice](https://github.com/Spikerko/spicy-lyrics/blob/main/docs/privacy.md) describes use of a Spotify token. AquaTune does not extract one. Spicy Lyrics uses the ordinary package review flow. Support remains unverified. Spotifast's [built-in lyrics](https://spotifast.rocks/using-spotifast/#lyrics) remain a separate feature.

## Bundled plugins

On 24 December 2026 the project owner used the ten [bundled plugins](../plugins/README.md) with music in Spotify Desktop 1.3.4.258 on Linux and reported them working. That session exposed rounding on the volume slider, which moves in steps of 10%. The fix was confirmed in the same client. Bundled plugins in Spotifast and in the MPRIS companion have only been tested with simulated playback.

## Verification and limits

AquaTune shares the catalog, installation logic, events and palettes. Each player supplies its own rendering and controls. Spotify Desktop 1.3.4.258 uses a web view. Spotifast 0.18.0 uses egui and a CLI. Browser selectors do not apply to native widgets. Private APIs, all Spotify components, arbitrary Custom Apps and universal extension support remain outside the verified set.

- The installed Linux Spotify client showed Marketplace next to Home and displayed 18 cards. A Chromium fixture checked persistent search, navigation, separate download identities, React and returning from a theme to a built-in palette. An isolated native Spotifast profile exercised Home, downloads, deferred installation and extension controls.
- Seek Song, Sleep Timer, Skip or Play Liked Songs and Volume Percentage ran on simulated playback in QuickJS. A separate WebKitGTK test rendered a React module.
- The same four extensions ran together offline in Chromium using test Spotify markup. Pressing 5 sought to 90 of 180 seconds. A track change triggered a skip. The volume widget displayed 60%. Sleep Timer opened with the AquaTune menu closed and accepted a 15-minute timer.
- The [tutorial plugin](plugin-tutorial.md) moved from 0:35 to 0:25 and clamped 0:03 to 0:00 in Chromium. It showed a hint with no selected track. The Spotifast egui demo invoked the actual QuickJS engine and produced `seek-to 25` on a simulated CLI.
- Browser tests cover [Playbar buttons and widgets](https://spicetify.app/docs/development/api-wrapper/classes/playbar/), labels, removal, History subscriptions and back/forward navigation. Spotify markup and native shortcut priorities vary by release. A URL change alone cannot instantiate an external application.
- Under Wine the Windows x64 installer added the CLI to the user PATH. A Spotifast demo build opened the native Marketplace and loaded public search results. Clicking the tutorial button sent a seek command through the Windows engine to a simulated player. Applying and restoring both adapters used fixture files. Native Windows playback, Swiftify Player and SpotX have not been verified.

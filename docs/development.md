# Developing AquaTune packages

## AquaTune API v1

Start with the [shared tutorial](plugin-tutorial.md) or `aquatune tutorial`. Run `aquatune create extension ./rewind-ten` for an executable example and editor types. The generated manifest declares `"aquatune": {"api": 1}`. AquaTune rejects unknown API versions when installing a package with a manifest. A bare JavaScript file lacks this version check.

`AquaTune.register({id, setup})` calls a synchronous `setup(api)` and returns an unload function. IDs contain 1 to 80 lowercase ASCII letters, digits, dots, hyphens or underscores and begin with a letter or digit. Each ID must be unique within a context. Return a cleanup function from `setup` to release resources such as timers. Unloading releases subscriptions, pages and buttons created through the API. Cleanup may be skipped if the host process exits.

| Member | Behavior |
| --- | --- |
| `client`, `mode` | Player is `spotify`, `spotifast` or `mpris` in the companion. Mode is `native` or `web`. |
| `supports(name)` | Tests for `player`, `events`, `settings`, `notify`, `ui.button`, `dom`, `ui.page`, `player.like` or `player.modes`. Individual tracks can still restrict playback actions. |
| `player.snapshot()` | Returns a fresh object with `track`, `positionMs`, `durationMs`, `playing`, `volume`, `liked`, `shuffle` and `repeat`. The last three are `null` when the player does not report them. A selected track has `title`, `artist`, `album` and `uri`. Missing strings are empty and a missing track is `null`. |
| `player` | `play()`, `pause()`, `toggle()`, `next()`, `previous()`, `seek(ms)` and `setVolume(level)`. Volume ranges from 0 to 1. Check `player.like` before `setLiked(liked)` and `player.modes` before `setShuffle(on)` or `setRepeat(mode)`. Repeat is `off`, `context` or `track`. |
| `on(event, fn)` | Subscribe to `track`, `playback`, `progress` or `volume`. The callback receives state. The return value unsubscribes. |
| `notify(message, error?, durationMs?)` | Shows a short message. Native Spotifast displays it in the plugin card. |
| `ui.button({label, onClick})` | Returns a control with an editable `label` and a `remove()` method. The click handler receives current state. |
| `ui.page({label, render})` | Adds a menu item in Spotify. `render(root)` receives the center pane and can return a cleanup function. Pages expose `open()`, `close()` and `remove()`. |
| `settings` | `get(key, fallback)`, `set(key, value)` and `remove(key)` store local JSON values under the plugin ID. The browser shares an origin with other scripts. Only run trusted code. |

QuickJS persists up to 128 KiB of settings per context. Storage belongs to the package ID and source. The engine leaves older settings without a recorded source untouched. The native bridge accepts up to 64 actions and eight commands per poll. Keep event handlers short. Events arrive as data changes and polling rates vary by player.

## Classic Spicetify extensions

```sh
aquatune create extension ./track-time --api spicetify
aquatune check ./track-time
aquatune pack ./track-time
aquatune install ./track-time
aquatune enable track-time
```

`create` generates a manifest, script, README and preview. `check` validates the manifest and local paths and hashes the files. `pack` creates an archive beside the directory. Verify execution separately.

AquaTune accepts GitHub repository names and direct GitHub blob or raw links. It resolves each ref to a commit before fetching files. For an ambiguous file link, specify `refs/heads/main`, `refs/tags/v1` or a full commit hash in the URL. With `--ref`, an `owner/repository` argument always selects the remote source, even if a matching directory exists locally.

Use repository-relative paths for scripts, schemes and CSS. In-player listings separate themes from extensions and require unique package names within each kind. Files hosted on GitHub Pages cannot be installed through a manifest.

For a manifest that contains both a Clock extension and a Clock theme, use `aquatune install ./clock --type extension --name Clock` or `aquatune install ./clock --type theme --name Clock`. The same selectors work with repositories and manifest links. Omit `--name` if only one entry matches the type.

```js
const {Player, Playbar, showNotification} = Spicetify;
new Playbar.Button("Track time", "clock", () => {
  const track = Player.data?.item;
  if (track) showNotification(track.name + " · " + Player.formatTime(Player.getProgress()));
});
```

Quit Spotify, run `aquatune apply spotify` and reopen it. In adapted Spotifast go to **Marketplace → Installed**. Simple actions and keyboard shortcuts appear as buttons on each card. On Linux **Open extension** can launch an optional WebKit module with separate storage. Marketplace stays in the player.

## Supported parts of window.Spicetify

- `Player.data` is `null` without a track. `getProgress()` and `getDuration()` return milliseconds. `seek(0.5)` seeks to the midpoint. Spotifast rounds to whole seconds.
- `songchange`, `onplaypause`, `onprogress` and `onvolumechange` use polled state. Keep a reference to the callback for removal.
- Basic operations are available on `Menu`, `ContextMenu`, `Topbar`, `Playbar`, `PopupModal`, `URI`, `LocalStorage` and `Keyboard`. The native context uses the current track. Controls depend on the host.
- Browser hosts include React 18, ReactDOM, ReactDOMServer and JSX factories. Bundle relative imports into a single file. Remote imports depend on browser and server policies.
- `CosmosAsync` is limited to public HTTPS requests. Private GraphQL, authorization APIs and full Custom App routing are unavailable.
- `Config` reports the active theme and extension names. CSS targets web views. AquaTune does not automatically run extra manifest resources or `include` scripts.

## Themes

```sh
aquatune create theme ./coral
aquatune check ./coral
aquatune install ./coral
aquatune theme coral --scheme lagoon
aquatune pack ./coral
```

Use named sections in `color.ini` with values such as `#abc`, `1D1D1D` or `12, 34, 56`. Web styles can use `--spice-main` and `--spice-rgb-main`. Put essential colors into the palette so the native player can use them. The first declared section is the default. Repeated sections merge and inherit colors from `[DEFAULT]`. Close the selected client before applying from the CLI. In Spotifast, confirm **Install & restart** to apply the first theme after exit.

## Verification

```sh
python3 build.py
python3 -m unittest discover -s tests -v
python3 -m compileall -q aquatune
ruff check aquatune tests build.py vendor.py packaging/windows/build.py
python3 tests/browser.py dist/aquatune-0.2.0.pyz
```

The full suite needs QuickJS-NG, Python Playwright and Chromium. Set `CHROME_BIN` to point to a specific browser. The browser suite uses local network fixtures without an account and checks the embedded React modules in the built archive. See [Windows packaging](windows.md) for the cross-build.

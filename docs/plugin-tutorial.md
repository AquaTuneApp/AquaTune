# One plugin for Spotify and Spotifast

Build a **−10 s** button. It rewinds the current track by ten seconds, stops at zero and offers a hint when no track is selected. The same JavaScript works in both players. AquaTune handles playback and places the button in the right part of each interface.

## 1. Create the project

Install a preview with AquaTune API v1. You can complete the first three steps with both players closed. The Windows installer includes QuickJS. The Linux Spotifast installer adds it to your user profile.

```sh
aquatune --version
aquatune create extension ./rewind-ten
cd rewind-ten
```

Choose a new directory. Run the remaining commands inside `rewind-ten`.

| File | What to change |
| --- | --- |
| `manifest.json` | Name, description, main script and API version |
| `rewind-ten.js` | Button and playback logic |
| `aquatune.d.ts` | Editor hints for the shared API |
| `README.md` and `preview.svg` | Instructions and artwork for the people who install your plugin |

## 2. Read the generated code

```js
/// <reference path="./aquatune.d.ts" />
AquaTune.register({
  id: "rewind-ten",
  setup({player, ui, on, notify}) {
    const button = ui.button({
      label: "−10 s",
      onClick({track, positionMs}) {
        if (!track) return notify("Select a track first");
        const target = Math.max(0, positionMs - 10_000);
        player.seek(target);
        notify(track.title + " · " + Math.round(target / 1000) + " s");
      }
    });

    /** @param {AquaTune.State} state */
    function updateLabel({track}) {
      button.label = track ? "−10 s" : "Select a track";
    }
    updateLabel(player.snapshot());
    on("track", updateLabel);
  }
});
```

`setup` runs once when AquaTune loads the plugin. The click handler receives fresh state each time. An empty player has `track === null`, so the early return avoids sending a seek command. All times in the plugin API use milliseconds. `Math.max` clamps the result to the start of the track.

Calling `updateLabel(player.snapshot())` sets the label for music that was already playing. The event subscription keeps it up to date when the track changes.

## 3. Check the behavior without an account

```sh
aquatune check .
aquatune test .
aquatune test . --press 1
```

`check` validates the manifest and calculates file hashes. `test` executes trusted code in QuickJS with temporary storage and a simulated player. It leaves your profile and real playback alone. Find the available actions in `labels`. Numbering for `--press` starts at one.

If you installed only the Linux CLI, add QuickJS for these tests.

```sh
python3 -m pip install --only-binary=:all: --target "$HOME/.local/share/aquatune/python" quickjs-ng==0.18.0.2
```

The demo track is three minutes long and starts at 35 seconds. Pressing the first button should produce these fields.

```json
{
  "commands": [{"action": "seek-to", "value": 25}],
  "labels": ["−10 s"],
  "note": "Demo · 25 s"
}
```

The Spotifast adapter converts milliseconds to whole seconds before sending the command. Now verify that both clients respond to it.

## 4. Install the same file in both players

```sh
aquatune install . --enable
```

The `--enable` option trusts and activates your code. Omit it when reviewing someone else's plugin. Install the directory so AquaTune can check the manifest's API version.

**Spotify Desktop**. Quit Spotify completely, run `aquatune apply spotify` and reopen Spotify. Open the AquaTune menu with the blue icon beside Home. Its label may be hidden in a narrow window.

**Spotifast**. Launch the adapted build and open **Marketplace → Installed → rewind-ten**. The button appears in your plugin's card. The engine watches the profile for changes. Restart the player after upgrading AquaTune itself to load the new engine. Installing an ordinary plugin does not require changing the theme.

| Test | Expected result in each player |
| --- | --- |
| No track selected | **Select a track** shows a hint. |
| Position near 0:35 | The button goes back to about 0:25. |
| Position near 0:03 | The button goes back to 0:00. |
| Pause or switch tracks | The action uses the current track and position. |

## 5. Change the behavior

Try rewinding 15 seconds. Change `10_000` to `15_000` and both copies of `−10 s` to `−15 s`. Run `aquatune test . --press 1` again. The value should now be 20. Keep the manifest name and plugin ID stable and install the new copy.

```sh
aquatune check .
aquatune install . --replace --enable
```

Apply the profile again with Spotify closed. Reopen **Installed** in Spotifast. Editing your source file alone leaves the installed copy unchanged.

## 6. Add optional features

Add `supports` to the arguments destructured by `setup`. Insert this block inside `setup` after the track subscription.

```js
if (supports("ui.page")) {
  ui.page({
    label: "Current track",
    render(root) {
      function draw(state) {
        root.textContent = state.track?.title ?? "Select a track";
      }
      draw(player.snapshot());
      return on("track", draw);
    }
  });
}
```

Spotify can show a page in the center of the player. Returning the unsubscribe function releases the listener when the page closes. The original button continues to work on Spotifast. Keep the shared entry point in a single plain `.js` file free of imports, React and direct references to Spotify's DOM.

To remember a preference, add `settings` to the setup arguments. Use `settings.set("seconds", 15)` and `settings.get("seconds", 10)`. Each player stores JSON values locally. Keep passwords and tokens out of plugin settings.

## 7. Package or disable your plugin

```sh
aquatune pack .
```

`../rewind-ten.zip` includes the manifest, script, instructions and preview. Move an existing archive before packing again. A recipient can extract the ZIP into a folder and use `aquatune install` with that directory. For GitHub distribution put the files and manifest at the repository root. Users can enter `owner/repo` in Marketplace or run `aquatune install owner/repo`.

Use `aquatune disable rewind-ten` to pause the plugin or `aquatune remove rewind-ten` to remove it. Run `aquatune apply spotify` with Spotify closed after changing the shared profile. Marketplace changes made directly inside Spotify are local to that client.

## Troubleshooting

- **Missing button** — check `aquatune list` and the enabled flag. Check local switches under Installed in Spotify. Spotifast needs the adapter and the QuickJS engine.
- **AquaTune is not defined** — launch the script from AquaTune with API v1. A standalone browser page has no host API.
- **Web extension detected** — use `.js` and remove dynamic imports for native compatibility.
- **Existing Spicetify plugin** — try installing its original script. For a minimal example run `aquatune create extension ../track-time --api spicetify`. See the [API guide](development.md) for supported features.

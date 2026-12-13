// SPDX-License-Identifier: GPL-3.0-only
/** AquaTune API v1. Available globally before the entry script runs. */
declare namespace AquaTune {
  type Client = "spotify" | "spotifast";
  type Mode = "native" | "web" | "panel";
  type Feature = "player" | "events" | "settings" | "notify" | "ui.button" | "ui.page" | "dom";
  type PlayerEvent = "track" | "playback" | "progress" | "volume";
  type Dispose = () => void;
  interface Track {
    title: string;
    artist: string;
    album: string;
    /** Empty when the client cannot resolve a Spotify URI. */
    uri: string;
  }
  interface State {
    track: Track | null;
    playing: boolean;
    positionMs: number;
    durationMs: number;
    /** A fraction from 0 to 1. */
    volume: number;
  }
  interface Player {
    snapshot(): State;
    play(): void;
    pause(): void;
    toggle(): void;
    next(): void;
    previous(): void;
    /** Absolute milliseconds. Commands currently round to whole seconds. */
    seek(ms: number): void;
    setVolume(level: number): void;
  }
  interface Settings {
    get<T = unknown>(key: string): T | null;
    get<T>(key: string, fallback: T): T;
    set(key: string, value: unknown): void;
    remove(key: string): void;
  }
  interface UI {
    button(options: {label: string; onClick(state: State): void}): {label: string; remove: Dispose};
    /** Only when supports("ui.page") is true. */
    page(options: {label: string; render(root: HTMLElement): void | Dispose}):
      {open(): void; close(): void; remove(): void};
  }
  interface Context {
    readonly client: Client;
    readonly mode: Mode;
    supports(feature: Feature): boolean;
    readonly player: Player;
    readonly settings: Settings;
    readonly ui: UI;
    on(event: PlayerEvent, callback: (state: State) => void): Dispose;
    notify(message: string, error?: boolean, durationMs?: number): void;
  }
  const apiVersion: 1;
  const client: Client;
  const mode: Mode;
  function supports(feature: Feature): boolean;
  function register(plugin: {id: string; setup(api: Context): void | Dispose}): Dispose;
}

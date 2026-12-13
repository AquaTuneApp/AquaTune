// SPDX-License-Identifier: GPL-3.0-only
(() => {
  const post = data => parent.postMessage(data, "*");
  let update;
  function init({memory, code, state, theme}) {
    const values = new Map(Object.entries(memory));
    let flush;
    function changed() {
      clearTimeout(flush);
      flush = setTimeout(() => post({type: "memory", values: Object.fromEntries(values)}), 100);
    }
    const storage = {
      get length() { return values.size; },
      key: i => Array.from(values.keys())[i] ?? null,
      getItem: k => values.get(String(k)) ?? null,
      setItem(k, v) { values.set(String(k), String(v)); changed(); },
      removeItem(k) { values.delete(String(k)); changed(); },
      clear() { values.clear(); changed(); }
    };
    Object.defineProperty(window, "localStorage", {value: storage});
    update = window.AquaTuneBridge({storage, initial: state, theme, client:"spotifast", mode:"panel",
      root: document.getElementById("controls"),
      send: (action, value) => post({type: "control", action, value})});
    window.addEventListener("error", e => post({type: "failure", message: e.message}));
    window.addEventListener("unhandledrejection", e => post({type: "failure", message: String(e.reason)}));
    if (code.includes("volume-bar")) {
      const bar = document.createElement("div");
      bar.dataset.testid = "now-playing-bar";
      const volume = document.createElement("div");
      volume.dataset.testid = "volume-bar";
      const slider = document.createElement("input");
      slider.type = "range"; slider.min = "0"; slider.max = "1"; slider.step = "0.01";
      slider.setAttribute("aria-label", "Volume");
      slider.value = state.volume || 0;
      slider.onchange = () => Spicetify.Player.setVolume(+slider.value);
      Spicetify.Player.addEventListener("onvolumechange", e => slider.value = e.data);
      volume.append(slider);
      bar.append(volume);
      document.body.append(bar);
    }
    const script = document.createElement("script");
    script.textContent = code;
    document.body.append(script);
    new ResizeObserver(() => post({type: "resize", height: document.body.offsetHeight})).observe(document.body);
    new MutationObserver(() => post({type: "dialog", open: !!document.querySelector("dialog[open]")}))
      .observe(document.body, {attributes: true, subtree: true, attributeFilter: ["open"]});
  }
  window.addEventListener("message", event => {
    if (event.source !== parent) return;
    const data = event.data;
    if (data.type === "init" && !update) init(data);
    if (data.type === "state" && update) update(data.state);
    if (data.type === "shortcut" && update) document.dispatchEvent(new KeyboardEvent("keydown",data));
  });
  post({type: "ready"});
})();

// SPDX-License-Identifier: GPL-3.0-only
// This silent example has no connection to the desktop players.
(() => {
  const el = id => document.getElementById(id);
  const player = document.querySelector(".player");
  const range = el("position");
  const bars = el("bars");
  const play = el("play");
  const duration = Number(range.max);
  const strokes = el("waves");
  for (let n = 0; n < 46; n++) {
    const line = document.createElementNS("http://www.w3.org/2000/svg", "path");
    const a = n / 45;
    line.setAttribute("d",
      "M 50 " + (420 + a * 170) +
      " C 480 " + (750 - a * 95) + ", 670 " + (530 - a * 355) + ", 920 " + (340 + a * 61) +
      " S 1310 " + (610 - a * 10) + ", 1600 " + (90 + a * 176));
    line.setAttribute("opacity", (0.07 + a * .48).toFixed(3));
    strokes.append(line);
  }
  const count = 70;
  for (let i = 0; i < count; i++) {
    const bar = document.createElement("i");
    const crest = .5 + .5 * Math.sin(i * .36);
    bar.style.height = Math.round(7 + (16 + crest * 25) * (.5 + .5 * Math.sin(i * 4.83))) + "px";
    bars.append(bar);
  }
  bars.classList.add("ready");
  let timer = null;
  const format = seconds => Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  function render(seconds) {
    range.value = String(seconds);
    const now = Number(range.value);
    el("time").value = format(now);
    range.setAttribute("aria-valuetext", format(now));
    for (let i = 0; i < count; i++) bars.children[i].classList.toggle("past", i >= now * count / duration);
    if (now >= duration) pause();
  }
  function pause() {
    clearInterval(timer);
    timer = null;
    player.classList.remove("playing");
    play.setAttribute("aria-label", "Запустить демо");
    play.querySelector("path").setAttribute("d", "M7 4 20 12 7 20Z");
  }
  play.addEventListener("click", () => {
    if (timer !== null) return pause();
    if (Number(range.value) === duration) render(0);
    player.classList.add("playing");
    play.setAttribute("aria-label", "Приостановить демо");
    play.querySelector("path").setAttribute("d", "M6 4h4v16H6zM14 4h4v16h-4z");
    timer = setInterval(() => render(Number(range.value) + 1), 1000);
  });
  range.addEventListener("input", () => {
    render(Number(range.value));
    el("message").textContent = "Попробуй перемотку";
  });
  el("rewind").addEventListener("click", () => {
    const before = Number(range.value);
    const after = Math.max(0, before - 10);
    render(after);
    el("message").textContent = before ? format(before) + " → " + format(after) : "Уже в начале";
  });
  render(Number(range.value));
  el("copy").addEventListener("click", async () => {
    const code = document.querySelector(".editor code");
    try {
      await navigator.clipboard.writeText(code.textContent);
      el("copy").textContent = "Скопировано";
    } catch {
      const selection = getSelection();
      selection.selectAllChildren(code);
      el("copy").textContent = "Выделено";
    }
    setTimeout(() => { el("copy").textContent = "Скопировать"; }, 1800);
  });
})();

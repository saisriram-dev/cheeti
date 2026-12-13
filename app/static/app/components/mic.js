// Mic buttons: the big round one (Home) and the small one next to text boxes.

import { $, SVG, esc, icon } from "../ui.js";
import { capture, voiceHint } from "../voice.js";

/** The mic pattern behind the big mic: bars of mixed heights (lib/studio.js moves them). */
const MIC_FIELD = `<div class="mic-field" data-mic-field aria-hidden="true">${
  Array.from({ length: 56 }, (_, k) => `<i style="--h:${22 + ((k * 37) % 70)}%"></i>`).join("")}</div>`;

/** The big mic: the bar pattern, rings, timer pill with a waveform, live words, and a hint. */
export function bigMicHTML({ title = "Speak a listing", aria = "Start speaking a listing" } = {}) {
  return `
    ${MIC_FIELD}
    <div class="mic-wrap big-mic" data-mic-wrap>
      <span class="ring"></span><span class="ring"></span><span class="ring"></span>
      <button type="button" class="mic-btn" data-action="big-mic" aria-pressed="false" aria-label="${esc(aria)}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true" data-mic-icon>${SVG.mic}</svg>
      </button>
    </div>
    <p class="mic-title">${esc(title)}</p>
    <div class="rec-pill" data-rec hidden><div class="wave" data-wave aria-hidden="true"></div><span class="rec-time" data-timer>00:00</span></div>
    <p class="mic-live" data-mic-live aria-live="polite"></p>
    <p class="mic-sub">${esc(voiceHint())}</p>`;
}

/**
 * Wire the big mic inside `root`. handlers: onText(text, original) | onBlob(blob, name), onError(message).
 * Returns {toggle, setWorking(text)}.
 */
export function bindBigMic(root, { onText, onBlob, onError, aria = "Start speaking a listing" }) {
  const wrap = $("[data-mic-wrap]", root);
  const btn = $('[data-action="big-mic"]', root);
  const live = $("[data-mic-live]", root);
  const pill = $("[data-rec]", root);
  const timer = $("[data-timer]", root);
  let clock = 0;
  const setOn = (on) => {
    wrap.classList.toggle("recording", on);
    pill.hidden = !on;
    btn.setAttribute("aria-pressed", String(on));
    btn.setAttribute("aria-label", on ? "Stop and send" : aria);
    $("[data-mic-icon]", root).innerHTML = on ? SVG.stop : SVG.mic;
    clearInterval(clock);
    if (on) {
      live.textContent = "Listening…";
      const start = Date.now();
      const tick = () => {
        const secs = Math.floor((Date.now() - start) / 1000);
        timer.textContent = `${String(Math.floor(secs / 60)).padStart(2, "0")}:${String(secs % 60).padStart(2, "0")}`;
      };
      tick();
      clock = setInterval(tick, 500);
    } else {
      timer.textContent = "00:00";
      if (live.textContent === "Listening…" || /tap to stop|Starting/.test(live.textContent)) live.textContent = "";
    }
  };
  const toggle = () => capture({
    wave: $("[data-wave]", root),
    onState: setOn,
    onInterim: (text) => { live.textContent = text; },
    onText, onBlob,
    onError: (message) => { live.textContent = ""; onError(message); },
  });
  return { toggle, setWorking: (text) => { live.textContent = text || ""; } };
}

/** Small round mic for next to a text box. */
export function miniMicHTML(label) {
  return `<button type="button" class="mini-mic" data-action="mini-mic" aria-pressed="false" aria-label="${esc(label)}">${icon("mic", "w-5 h-5")}</button>`;
}

/** Wire a small mic: words go into `input`; onText(text, original) runs when it stops.
 *  While Sarvam reads the recording, the box says "Reading your voice note…" and the mic is busy. */
export function bindMiniMic(button, input, { onText, onError }) {
  const hint = input ? input.getAttribute("placeholder") || "" : "";
  return () => capture({
    onState: (on) => {
      button.setAttribute("aria-pressed", String(on));
      button.classList.toggle("listening-small", on);
      if (input && on) input.setAttribute("placeholder", "Listening…");
      else if (input && input.getAttribute("placeholder") === "Listening…") input.setAttribute("placeholder", hint);
    },
    onReading: (on) => {
      if (on) button.setAttribute("aria-busy", "true"); else button.removeAttribute("aria-busy");
      if (input) input.setAttribute("placeholder", on ? "Reading your voice note…" : hint);
    },
    onInterim: (text) => { if (input && !/^(Starting|Recording)/.test(text)) input.value = text; },
    onText: (text, original) => { if (input) input.value = text; onText(text, original); },
    onError,
  });
}

// PIN entry used by the privacy center: a PIN sheet (reveal a number, delete everything),
// the full-screen app lock, and a "show for 30 seconds" number reveal.

import { api, app } from "../api.js";
import { $, $$, closeSheet, esc, sheet } from "../ui.js";

export const REVEAL_SECONDS = 30;

/** Dots + keypad markup. `id` keeps labels unique when two pads are on screen. */
export function pinPadHTML(id = "pin") {
  const demo = app.me && app.me.is_demo && app.me.demo_pin;
  return `
    <p class="label" id="${id}-label">4-digit PIN${demo ? ` <span class="demo-pin">Demo PIN ${esc(app.me.demo_pin)}</span>` : ""}</p>
    <div class="pin-dots" data-dots role="img" aria-labelledby="${id}-label" aria-describedby="${id}-count" tabindex="0"><i></i><i></i><i></i><i></i></div>
    <p id="${id}-count" class="sr-only" aria-live="polite">0 of 4 digits</p>
    <div class="pinpad" role="group" aria-label="PIN keypad">
      ${[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<button type="button" data-key="${n}" aria-label="${n}">${n}</button>`).join("")}
      <button type="button" class="k-fn" data-key="clear" aria-label="Clear PIN">Clear</button>
      <button type="button" data-key="0" aria-label="0">0</button>
      <button type="button" class="k-fn" data-key="back" aria-label="Delete last digit">⌫</button>
    </div>
    <p class="form-err" data-err role="alert" hidden></p>`;
}

/** Wire a pad inside `box`. `onFull(pin)` runs at 4 digits. Returns {press, error, reset, pin}. */
export function bindPinPad(box, onFull) {
  let pin = "";
  const dots = $$("[data-dots] i", box);
  const err = $("[data-err]", box);
  const draw = () => {
    dots.forEach((d, i) => d.classList.toggle("on", i < pin.length));
    $("[aria-live]", box).textContent = `${pin.length} of 4 digits`;
  };
  const pad = {
    pin: () => pin,
    reset() { pin = ""; draw(); },
    error(message) {
      err.textContent = message || "";
      err.hidden = !message;
      if (!message) return;
      const row = $("[data-dots]", box);
      row.classList.remove("shake");
      void row.offsetWidth;
      row.classList.add("shake");
    },
    press(key) {
      if (key === "back") pin = pin.slice(0, -1);
      else if (key === "clear") pin = "";
      else if (/^\d$/.test(key) && pin.length < 4) pin += key;
      draw();
      if (pin.length === 4 && /^\d$/.test(key)) onFull(pin);
    },
  };
  box.addEventListener("click", (event) => {
    const key = event.target.closest("[data-key]");
    if (key) pad.press(key.dataset.key);
  });
  box.addEventListener("keydown", (event) => {
    if (event.target.matches && event.target.matches("input, textarea, select")) return;
    if (/^\d$/.test(event.key)) { event.preventDefault(); pad.press(event.key); }
    else if (event.key === "Backspace") { event.preventDefault(); pad.press("back"); }
  });
  return pad;
}

/** Ask for the PIN in a sheet and POST it. Resolves with the response data, or null if closed.
 *  Wrong PIN (401) and locked (423) stay in the sheet with the server's message.
 *  `extra(pad)` adds body fields; returning null stops the send (it can call pad.error). */
export function askPin({ title, text = "", url, extra = () => ({}), before = "" }) {
  return new Promise((resolve) => {
    let done = false;
    let busy = false;
    const s = sheet({
      title,
      body: `${text ? `<p class="text-[15px] text-slate-700">${esc(text)}</p>` : ""}${before}<div class="mt-3" data-pin-box>${pinPadHTML("sheet-pin")}</div>`,
      onClose: () => { if (!done) resolve(null); },
    });
    const box = $("[data-pin-box]", s.el);
    const pad = bindPinPad(box, async (pin) => {
      if (busy) return;
      const body = extra(pad);
      if (!body) { pad.reset(); return; }
      busy = true;
      pad.error("");
      const res = await api(url, { method: "POST", body: { ...body, pin } });
      busy = false;
      if (res.ok) { done = true; resolve(res.data); s.close(); return; }
      pad.reset();
      pad.error(res.error);
    });
    if (!before) $("[data-dots]", box).focus({ preventScroll: true });
  });
}

/** "Show owner number" style reveal: masked -> full for 30 s -> masked. `el` holds the number. */
export function revealFor(el, phone, button) {
  const masked = el.dataset.masked || el.textContent;
  el.dataset.masked = masked;
  el.innerHTML = `<a href="tel:+91${esc(phone)}" class="font-num underline" aria-label="Call ${esc(phone.split("").join(" "))}">${esc(phone.replace(/^(\d{5})(\d{5})$/, "$1 $2"))}</a>`;
  if (button) button.hidden = true;
  const note = document.createElement("span");
  note.className = "reveal-note";
  note.setAttribute("aria-live", "polite");
  el.after(note);
  let left = REVEAL_SECONDS;
  const tick = () => { note.textContent = `Hides in ${left}s`; };
  tick();
  const timer = setInterval(() => {
    left -= 1;
    if (left > 0 && document.contains(el)) { tick(); return; }
    clearInterval(timer);
    el.textContent = masked;
    note.remove();
    if (button) button.hidden = false;
  }, 1000);
}

/** The PIN sheet for a reveal, then show it for 30 s. */
export async function revealNumber({ url, el, button, title = "Show owner number" }) {
  const got = await askPin({ title, text: "Enter your PIN. The number shows for 30 seconds, then hides again.", url });
  if (got && got.phone) {
    closeSheet();
    revealFor(el, got.phone, button);
  }
}

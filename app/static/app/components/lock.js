// App lock: "Lock" in More, or 5 minutes without a tap -> full-screen PIN pad.
// The PIN is checked by POST /api/auth/verify-pin (demo brokers use their demo PIN).

import { api, app, shortName } from "../api.js";
import { $, closeSheet, esc, icon, storageGet, storageSet } from "../ui.js";
import { stopAll, stopSpeaking } from "../voice.js";
import { bindPinPad, pinPadHTML } from "./pin.js";

export const IDLE_MS = 5 * 60 * 1000;
const LOCK_KEY = "cheeti.locked.v1";
const BARE = /^#\/(welcome|login)\b/;
let idleTimer = null;
let overlay = null;

export const isLocked = () => Boolean(overlay);

/** Lock the app now (not on the welcome / login screens). */
export function lockNow() {
  if (overlay || BARE.test(location.hash)) return;
  stopAll();
  stopSpeaking();
  closeSheet();
  storageSet(LOCK_KEY, "1");
  overlay = document.createElement("div");
  overlay.className = "lock-screen";
  overlay.setAttribute("role", "dialog");
  overlay.setAttribute("aria-modal", "true");
  overlay.setAttribute("aria-labelledby", "lock-title");
  overlay.innerHTML = `
    <div class="lock-card">
      <span class="lock-ico" aria-hidden="true">${icon("lock", "w-7 h-7")}</span>
      <h1 id="lock-title" class="font-display text-3xl font-extrabold tracking-tight mt-3">Cheeti is locked</h1>
      <p class="text-sm mt-1 lock-sub">${esc(shortName())} · enter your PIN to open</p>
      <div class="mt-4 text-left" data-lock-pad>${pinPadHTML("lock-pin")}</div>
      <button type="button" class="btn-link mt-3" data-lock-out>Not you? Log out</button>
    </div>`;
  document.body.appendChild(overlay);
  $("#shell").inert = true;
  const box = $("[data-lock-pad]", overlay);
  let busy = false;
  const pad = bindPinPad(box, async (pin) => {
    if (busy) return;
    busy = true;
    const res = await api("/api/auth/verify-pin", { method: "POST", body: { pin } });
    busy = false;
    if (res.ok) { unlock(); return; }
    pad.reset();
    pad.error(res.error);
  });
  $("[data-lock-out]", overlay).addEventListener("click", async () => {
    await api("/api/auth/logout", { method: "POST" });
    unlock();
    location.hash = "#/login";
    location.reload();
  });
  $("[data-dots]", overlay).focus({ preventScroll: true });
}

function unlock() {
  if (!overlay) return;
  overlay.remove();
  overlay = null;
  $("#shell").inert = false;
  storageSet(LOCK_KEY, "");
  poke();
}

/** Any tap or key: restart the 5-minute idle timer. */
function poke() {
  clearTimeout(idleTimer);
  if (!overlay) idleTimer = setTimeout(lockNow, IDLE_MS);
}

/** Start the idle timer; stay locked across a reload if the app was locked. */
export function startLock() {
  for (const name of ["pointerdown", "keydown", "touchstart", "wheel"]) {
    document.addEventListener(name, poke, { passive: true, capture: true });
  }
  // Keys typed while locked go to the lock pad only (not to the page behind it).
  document.addEventListener("keydown", (event) => {
    if (overlay && !overlay.contains(event.target)) {
      event.stopImmediatePropagation();
      const dots = $("[data-dots]", overlay);
      if (dots) dots.focus({ preventScroll: true });
    }
  }, true);
  if (storageGet(LOCK_KEY) === "1" && app.me) lockNow();
  poke();
}

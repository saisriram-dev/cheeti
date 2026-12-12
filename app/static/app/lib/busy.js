// F14: one user action = one Idempotency-Key, and its button is busy while the request runs.
//
// A click (or a form submit) starts an "action". api.js asks actionKey(path) for the key of
// every POST/PATCH/DELETE: the same button tapped twice within DOUBLE_TAP_MS reuses the
// SAME key, so the server answers the second tap with the first result (nothing twice).
// While a request runs, the button that started it is disabled (aria-busy) and comes back
// when the request ends (success or error). A tap on a busy button is swallowed.

const DOUBLE_TAP_MS = 1500;   // same button again this fast = the same action
const ACTION_MS = 4000;       // a request this long after the tap still belongs to it
const BUTTONS = 'button, [role="button"], input[type="submit"], a.btn-solid, a.btn-ink, a.btn-outline';

let current = null;           // {key, at, btn, counts: Map(path -> n)}
const lastByButton = new WeakMap();

/** A fresh random key (works on plain http too, where randomUUID may be missing). */
export function freshKey() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  const bytes = new Uint8Array(16);
  (window.crypto || {}).getRandomValues ? crypto.getRandomValues(bytes) : bytes.forEach((_, i) => { bytes[i] = Math.random() * 256; });
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function start(btn) {
  const now = Date.now();
  const last = btn ? lastByButton.get(btn) : null;
  const key = last && now - last.at < DOUBLE_TAP_MS ? last.key : freshKey();
  if (btn) lastByButton.set(btn, { key, at: now });
  current = { key, at: now, btn, counts: new Map() };
}

function onAct(event) {
  const btn = event.type === "submit"
    ? (event.submitter || (event.target && event.target.querySelector && event.target.querySelector('[type="submit"]')))
    : event.target && event.target.closest && event.target.closest(BUTTONS);
  if (btn && btn.dataset && btn.dataset.busy === "1") {  // still working on the first tap
    event.preventDefault();
    event.stopImmediatePropagation();
    return;
  }
  if (event.type === "click" && !btn) return;
  start(btn || null);
}

document.addEventListener("click", onAct, true);
document.addEventListener("submit", onAct, true);

/** {key, btn} for a write request to `path` (a fresh key when no tap started it). */
export function actionKey(path) {
  if (!current || Date.now() - current.at > ACTION_MS) return { key: freshKey(), btn: null };
  const route = String(path).split("?")[0];
  const n = (current.counts.get(route) || 0) + 1;   // 2nd call to the same route in one action
  current.counts.set(route, n);
  return { key: n === 1 ? current.key : `${current.key}.${n}`, btn: current.btn };
}

/** Disable a button while `promise` runs; returns a function that gives it back. */
export function hold(btn) {
  if (!btn || btn.dataset.busy === "1" || !btn.isConnected) return () => {};
  const wasDisabled = btn.disabled;
  btn.dataset.busy = "1";
  btn.setAttribute("aria-busy", "true");
  if ("disabled" in btn) btn.disabled = true;
  return () => {
    delete btn.dataset.busy;
    btn.removeAttribute("aria-busy");
    if ("disabled" in btn) btn.disabled = wasDisabled;
  };
}

/** Run `fn` with `btn` busy (for clicks that do several steps before their request). */
export async function busyWhile(btn, fn) {
  const release = hold(btn);
  try { return await fn(); } finally { release(); }
}

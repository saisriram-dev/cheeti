// The Judge tour (F10): 7 coach marks across the app. Skippable, keyboard accessible
// (Tab inside, Enter / → next, ← back, Esc skip), and no motion with prefers-reduced-motion.

import { api, app } from "../api.js";
import { esc, reducedMotion, toast } from "../ui.js";

const WAIT_MS = 2500;

/** Each stop: where to go, what to point at (first match wins), and what to say. */
const STOPS = [
  { hash: "#/home", target: ['[data-action="big-mic"]'], title: "Speak a listing",
    text: "Tap the mic and say a property in Telugu-English, Hindi-English or English. Cheeti makes the card, finds matching clients and writes the WhatsApp text." },
  { hash: "#/home", target: ['[data-action="talk"]'], title: "Talk mode",
    text: "Hands-free: Cheeti asks only for what's missing, in the language you spoke. Made for driving between sites." },
  { hash: "#/deals", target: ["[data-page-title]"], title: "Deals + money",
    text: "Every client ↔ flat becomes a deal: sent, visit, negotiating, closed. Cheeti keeps the commission math in whole rupees." },
  { hash: "#/network", target: ["[data-page-title]"], title: "Blind network",
    text: "Other brokers see a blind card only: never your owner, address or name. Names are revealed when both agree on the split; the 90-day lock starts when both PIN-confirm." },
  { hash: "#/privacy", target: ["[data-page-title]"], title: "Private by default",
    text: "Phone numbers are encrypted and masked. A full number needs your PIN. Export or delete everything here." },
  { hash: "#/plans", target: ["[data-page-title]"], title: "Plan & billing",
    text: "Free, Pro or Team. Ravi is on Pro. Payments go through a licensed payment company. Without keys it's a sandbox: no real money moves." },
  { hash: null, target: [".ss-steps", "[data-page-title]"], title: "SafeSplit timeline",
    text: "A PIN-confirmed co-broking agreement, a 90-day Deal Lock for closes done in Cheeti, payment through the payment company, released to both brokers, every step in a hash-checked ledger." },
];

let state = null;   // {i, hash, intro, el, onKey, onHash, moving}

/** The newest co-deal of mine, for the SafeSplit stop (null when there is none). */
async function latestCodeal() {
  const res = await api("/api/network/active");
  const list = res.ok && Array.isArray(res.data) ? res.data : [];
  return list.length ? list[0].intro_id : null;
}

/** The first selector found in the NEW page (`old` = the page box before navigating). The
 *  preferred selector gets the whole wait; the fallbacks only count once it runs out. */
function waitFor(selectors, old) {
  return new Promise((resolve) => {
    const started = performance.now();
    const look = () => {
      const page = document.querySelector("#view .page[data-current]");
      const late = performance.now() - started > WAIT_MS;
      const fresh = page && page !== old;
      const found = fresh ? (late ? selectors.map((s) => page.querySelector(s)).find(Boolean)
        : page.querySelector(selectors[0])) : null;
      if (found || late) resolve(found || null);
      else requestAnimationFrame(look);
    };
    look();
  });
}

/** The router focuses the new page title once a page has rendered: keep focus on the tour. */
function holdFocus(button) {
  const stolen = () => state && document.contains(button) && document.activeElement
    && document.activeElement.matches("[data-page-title]");
  const back = () => { if (stolen()) button.focus({ preventScroll: true }); };
  document.addEventListener("focusin", back);
  [150, 600, 1500].forEach((ms) => setTimeout(back, ms));   // also when focusin doesn't fire
  setTimeout(() => document.removeEventListener("focusin", back), WAIT_MS);
}

function unmark() {
  document.querySelectorAll(".tour-target").forEach((el) => el.classList.remove("tour-target"));
}

function card(stop, i, extra = "") {
  const last = i === STOPS.length - 1;
  return `
    <p class="tour-step font-num" aria-hidden="true">${i + 1} / ${STOPS.length}</p>
    <h2 class="tour-title" id="tour-title">${esc(stop.title)}</h2>
    <p class="tour-text" id="tour-text">${esc(stop.text)}</p>
    ${extra}
    <div class="tour-btns">
      <button type="button" class="btn-ghost btn-sm" data-tour="skip">Skip tour</button>
      <span class="flex-1"></span>
      ${i ? '<button type="button" class="btn-ghost btn-sm" data-tour="back">Back</button>' : ""}
      <button type="button" class="btn-solid btn-sm" data-tour="next">${last ? "Done" : "Next"}</button>
    </div>`;
}

async function show(i) {
  if (!state) return;
  state.i = i;
  const stop = STOPS[i];
  let hash = stop.hash;
  let extra = "";
  if (!hash) {   // the SafeSplit stop: my newest co-deal, or offer to stage one
    state.intro = state.intro || await latestCodeal();
    if (!state) return;
    hash = state.intro ? `#/network/deal/${state.intro}` : "#/network";
    if (!state.intro && app.me && app.me.is_demo) {
      extra = '<button type="button" class="btn-ghost btn-sm mt-3" data-tour="stage">Stage the SafeSplit scene</button>';
    }
  }
  state.moving = true;
  state.hash = hash;
  const old = location.hash !== hash ? document.querySelector("#view .page[data-current]") : null;
  if (old) location.hash = hash;
  const targets = stop.hash || state.intro ? stop.target : ["[data-page-title]"];   // no co-deal: no timeline
  const el = await waitFor(targets, old);
  if (!state || state.i !== i) return;
  state.moving = false;
  unmark();
  if (el) {
    el.classList.add("tour-target");
    el.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
  }
  state.el.innerHTML = card(stop, i, extra);
  const next = state.el.querySelector('[data-tour="next"]');
  next.focus({ preventScroll: true });
  holdFocus(next);
}

async function stage() {
  const btn = state && state.el.querySelector('[data-tour="stage"]');
  if (btn) { btn.disabled = true; btn.textContent = "Staging…"; }
  const res = await api("/api/demo/safesplit-scene", { method: "POST" });
  if (!state) return;
  if (!res.ok) { toast(res.error); if (btn) { btn.disabled = false; btn.textContent = "Stage the SafeSplit scene"; } return; }
  state.intro = res.data.intro_id;
  toast("SafeSplit scene ready: 50/50 PIN-confirmed, Deal Lock on");
  show(state.i);
}

export function endTour() {
  if (!state) return;
  document.removeEventListener("keydown", state.onKey, true);
  window.removeEventListener("hashchange", state.onHash);
  state.el.remove();
  unmark();
  state = null;
}

/** Open the tour at stop 1 (any earlier tour closes first). */
export function startTour() {
  endTour();
  const el = document.createElement("aside");
  el.className = "tour";
  el.setAttribute("role", "dialog");
  el.setAttribute("aria-modal", "false");
  el.setAttribute("aria-labelledby", "tour-title");
  el.setAttribute("aria-describedby", "tour-text");
  document.body.appendChild(el);
  const onKey = (event) => {
    if (!state) return;
    const inside = state.el.contains(document.activeElement);
    if (event.key === "Escape") { event.preventDefault(); endTour(); toast("Tour skipped"); }
    else if (inside && event.key === "ArrowRight") { event.preventDefault(); next(); }
    else if (inside && event.key === "ArrowLeft" && state.i) { event.preventDefault(); show(state.i - 1); }
  };
  // the judge left the tour route on their own (tab bar, back): the tour steps aside
  const onHash = () => { if (state && !state.moving && location.hash !== state.hash) endTour(); };
  state = { i: 0, hash: STOPS[0].hash, intro: null, el, onKey, onHash, moving: true };
  el.addEventListener("click", (event) => {
    const b = event.target.closest("[data-tour]");
    if (!b) return;
    const what = b.dataset.tour;
    if (what === "skip") { endTour(); toast("Tour skipped"); }
    else if (what === "back") show(state.i - 1);
    else if (what === "next") next();
    else if (what === "stage") stage();
  });
  document.addEventListener("keydown", onKey, true);
  window.addEventListener("hashchange", onHash);
  show(0);
}

function next() {
  if (!state) return;
  if (state.i >= STOPS.length - 1) { endTour(); toast("That's Cheeti. Try the mic!"); return; }
  show(state.i + 1);
}

export const tourStops = () => STOPS.map((s) => s.title);

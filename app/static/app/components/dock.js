// The Voice Dock: one mic at the bottom centre of every screen, in thumb reach. It never has its own
// logic: it presses the page's own voice button (the big mic on Home, the mini mic on Ask / Update),
// or takes the broker Home and presses the big mic there. While that button records, the dock shows
// the clock and the words as they come in, so a broker who scrolled away never loses the recording.
// The dock tucks away while the page's own mic is on screen: one mic in view at a time.

import { $, SVG, reducedMotion } from "../ui.js";

const PAGE_MIC = '#view [data-action="big-mic"], #view .mini-mic';
const BIG_MIC = '#view [data-action="big-mic"]';
const WAIT_MS = 5000;

let target = null;       // the page's voice button the dock presses
let watch = null;        // MutationObserver on target's aria-pressed
let seen = null;         // IntersectionObserver: is the big mic itself on screen?
let liveWatch = null;    // MutationObserver on the page's live words
let clock = 0;
let started = 0;

const visible = (el) => Boolean(el && el.isConnected && el.getClientRects().length);
const dock = () => $("#dock");

/** The voice button this page offers (only one the broker can see). */
function pageMic() {
  return Array.from(document.querySelectorAll(PAGE_MIC)).find(visible) || null;
}

/** "Speak a listing" / the mini mic's own label ("Speak an inventory update"). */
function labelFor(el) {
  if (!el || el.matches('[data-action="big-mic"]')) return "Speak a listing";
  return el.getAttribute("aria-label") || "Speak";
}

function setRec(on) {
  const box = dock();
  if (!box) return;
  const mic = $("[data-dock-mic]", box);
  box.classList.toggle("is-rec", on);
  $("[data-dock-ico]", box).innerHTML = on ? SVG.stop : SVG.mic;
  mic.setAttribute("aria-pressed", String(on));
  mic.setAttribute("aria-label", on ? "Stop and send" : labelFor(target));
  $("[data-dock-label]", box).textContent = on ? "Listening…" : labelFor(target);
  $("[data-dock-sub]", box).textContent = on ? "Tap to stop and send" : "Tap, talk, done";
  clearInterval(clock);
  const time = $("[data-dock-time]", box);
  if (on) {
    started = Date.now();
    const tick = () => {
      const s = Math.floor((Date.now() - started) / 1000);
      time.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    };
    tick();
    clock = setInterval(tick, 500);
  } else {
    time.textContent = "00:00";
    const live = $("[data-dock-live]", box);
    live.hidden = true;
    live.textContent = "";
  }
}

/** Follow the page's live words ("Listening…", interim text) into the bubble above the dock. */
function followLive() {
  if (liveWatch) liveWatch.disconnect();
  const src = $("#view [data-mic-live]");
  const out = $("[data-dock-live]", dock());
  if (!src || !out) return;
  const copy = () => {
    const text = src.textContent.trim();
    const rec = dock().classList.contains("is-rec");
    out.textContent = text;
    out.hidden = !text || !rec;
  };
  liveWatch = new MutationObserver(copy);
  liveWatch.observe(src, { childList: true, characterData: true, subtree: true });
}

/** Point the dock at this page's voice button (called whenever the page changes). */
function retarget() {
  const box = dock();
  if (!box || box.hidden) return;
  const next = pageMic();
  if (next === target && target && target.isConnected) return;
  if (watch) watch.disconnect();
  if (seen) seen.disconnect();
  target = next;
  box.classList.remove("is-tucked");
  setRec(Boolean(target && target.getAttribute("aria-pressed") === "true"));
  if (!target) return;
  watch = new MutationObserver(() => setRec(target.getAttribute("aria-pressed") === "true"));
  watch.observe(target, { attributes: true, attributeFilter: ["aria-pressed"] });
  if (target.matches(BIG_MIC)) followLive();
  // one mic on screen at a time: while the page's own mic is visible, the dock steps aside
  const wrap = target.closest("[data-mic-wrap]") || target;
  seen = new IntersectionObserver(([e]) => box.classList.toggle("is-tucked", e.isIntersecting), { threshold: 0.35 });
  seen.observe(wrap);
}

/** Wait (up to 5 s) for the page's big mic after a route change. */
function whenBigMic() {
  return new Promise((resolve) => {
    const t0 = Date.now();
    const look = () => {
      const el = $(BIG_MIC);
      if (visible(el)) return resolve(el);
      if (Date.now() - t0 > WAIT_MS) return resolve(null);
      setTimeout(look, 80);
    };
    look();
  });
}

function press(el) {
  if (el.matches(BIG_MIC)) {
    const wrap = el.closest("[data-mic-wrap]") || el;
    wrap.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
  }
  el.click();
}

async function onMic(event) {
  event.preventDefault();
  const here = pageMic();
  if (here) { press(here); return; }
  if (!/^#\/home\b/.test(location.hash)) location.hash = "#/home";
  const big = await whenBigMic();
  if (big) press(big);
}

async function onType(event) {
  event.preventDefault();
  const here = () => $('#view [data-action="type"]');
  if (!visible(here())) {
    location.hash = "#/home";
    await whenBigMic();
  }
  const btn = here();
  if (btn) btn.click();
}

/** Wire the dock once (main.js). */
export function startDock() {
  document.addEventListener("click", (event) => {
    const el = event.target instanceof Element ? event.target : null;
    if (!el || !el.closest("#dock")) return;
    if (el.closest("[data-dock-mic]")) onMic(event);
    else if (el.closest("[data-dock-type]")) onType(event);
  });
  let queued = false;
  const queue = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; retarget(); });
  };
  new MutationObserver(queue).observe($("#view"), { childList: true, subtree: true });
  new MutationObserver(queue).observe(dock(), { attributes: true, attributeFilter: ["hidden"], childList: true });
  window.addEventListener("hashchange", queue);
  awayOnScroll();
  queue();
}

/** Reading down a long page, the dock steps aside; the first move back up (or a new page) brings it back. */
function awayOnScroll() {
  let last = window.scrollY, ticking = false;
  const box = dock();
  const check = () => {
    ticking = false;
    const y = window.scrollY;
    const delta = y - last;
    if (Math.abs(delta) < 8) return;
    box.classList.toggle("is-away", delta > 0 && y > 160);
    last = y;
  };
  window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(check); } }, { passive: true });
  window.addEventListener("hashchange", () => { box.classList.remove("is-away"); last = window.scrollY; });
}

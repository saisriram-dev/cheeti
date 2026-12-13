// Cheeti Studio motion for /app (vanilla, no CDN). A cursor that says "Speak" over every mic, a light that
// follows it across cards and the background, a soft tilt on tiles, magnetic primary buttons, a ping on tap,
// a scroll line under the top bar, and the mic pattern behind the big mic: bars that breathe, swell near the
// cursor and follow the real voice level while recording. Mouse-only bits need a fine pointer; under
// prefers-reduced-motion nothing moves (the CSS in studio.css keeps everything readable without this file).

const html = document.documentElement;
const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const finePointer = () => window.matchMedia("(hover: hover) and (pointer: fine)").matches;

const MIC = ".mic-btn, .mini-mic, .talk-orb, .side-cta, [data-action='big-mic'], [data-action='talk']";
const LABELS = [
  [MIC, "Speak", "is-mic"],
  [".play-btn", "Play", "is-mic"],
  ["a.card, .l-card, .c-row, .quick a, a.row, .demo-card, .net-home", "Open", "is-open"],
  ["a, button, label, summary, [role='tab'], [role='radio'], [role='button']", "", "is-link"],
];
const TEXT = "input, textarea, select, [contenteditable='true']";
const DARK = ".sidenav, .hero-card, .on-dark, .brief-card, .talk, .lock-screen, .ld-cover, .toast, .tour, .slide:first-child";
const LIT = ".card, .guide, .match, .inv-slip, .menu, .rows, .pv-promises, .c-row, .deal-card, .net-card, .demo-card, .count-tile, .stat-tile, .quick a";
const TILT = ".quick a, .demo-card, .plan-card, .lang-opt";
const MAGNET = ".btn-solid, .big-mic .mic-btn, .play-btn, .side-cta, .top-theme";

const clamp = (n, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, n));
const make = (tag, cls) => { const el = document.createElement(tag); el.className = cls; el.setAttribute("aria-hidden", "true"); return el; };
const elementOf = (e) => (e.target instanceof Element ? e.target : null);

/** Mouse only: the dot + lagging ring cursor, the background spot, card light, tilt and magnets in one frame loop. */
function pointerFx() {
  if (!finePointer() || reduced()) return;
  const dot = make("div", "ap-cur-dot");
  const ring = make("div", "ap-cur-ring");
  document.body.append(dot, ring);
  html.classList.add("ap-cursor");
  const spot = document.querySelector(".ap-spot");
  let x = -200, y = -200, rx = x, ry = y, frame = 0, last = null, mode = "";
  let tilted = null, pulled = null, moved = false, over = null;

  const paint = () => {
    frame = 0;
    if (moved) { moved = false; follow(over); }
    rx += (x - rx) * 0.18;
    ry += (y - ry) * 0.18;
    dot.style.transform = `translate3d(${x}px, ${y}px, 0)`;
    ring.style.transform = `translate3d(${rx.toFixed(1)}px, ${ry.toFixed(1)}px, 0)`;
    if (spot) spot.style.transform = `translate3d(${rx.toFixed(0)}px, ${ry.toFixed(0)}px, 0)`;
    if (Math.abs(x - rx) + Math.abs(y - ry) > 0.3) frame = requestAnimationFrame(paint);
  };

  const onMove = (e) => {
    if (e.pointerType && e.pointerType !== "mouse") return;
    x = e.clientX; y = e.clientY;
    if (dot.style.opacity !== "1") { dot.style.opacity = "1"; ring.style.opacity = "1"; html.classList.add("ap-spot-on"); }
    if (!frame) frame = requestAnimationFrame(paint);
    const t = elementOf(e);
    if (t !== last) {
      last = t;
      let next = "", label = "";
      if (t && t.closest(TEXT)) next = "is-text";
      else for (const [sel, text, cls] of LABELS) { if (t && t.closest(sel)) { next = cls; label = text; break; } }
      if (next !== mode) { if (mode) ring.classList.remove(mode); if (next) ring.classList.add(next); mode = next; }
      if (ring.textContent !== label) ring.textContent = label;
      ring.classList.toggle("on-dark", Boolean(t && t.closest(DARK)));
    }
    over = t;
    moved = true;  // light, tilt and magnets: once per frame in paint(), not on every mouse event
  };

  /** Card light, tile tilt and magnetic buttons for the element under the cursor (reads layout once a frame). */
  const follow = (t) => {
    const card = t && t.closest(LIT);
    if (card) {
      const r = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${Math.round(x - r.left)}px`);
      card.style.setProperty("--my", `${Math.round(y - r.top)}px`);
      card.style.setProperty("--px", ((x - r.left) / r.width - 0.5).toFixed(3));
      card.style.setProperty("--py", ((y - r.top) / r.height - 0.5).toFixed(3));
    }
    const tilt = t && t.closest(TILT);
    if (tilted && tilted !== tilt) tilted.style.rotate = "";
    tilted = tilt;
    if (tilt) {
      const r = tilt.getBoundingClientRect();
      const px = (x - r.left) / r.width - 0.5, py = (y - r.top) / r.height - 0.5;
      const amount = Math.hypot(px, py);
      tilt.style.rotate = amount < 0.02 ? "" : `${(-py).toFixed(3)} ${px.toFixed(3)} 0 ${(amount * 7).toFixed(2)}deg`;
    }
    const pull = t && t.closest(MAGNET);
    if (pulled && pulled !== pull) pulled.style.translate = "";
    pulled = pull && !pull.disabled ? pull : null;
    if (pulled) {
      const r = pulled.getBoundingClientRect();
      const dx = (x - (r.left + r.width / 2)) * 0.2, dy = (y - (r.top + r.height / 2)) * 0.28;
      pulled.style.translate = `${dx.toFixed(1)}px ${dy.toFixed(1)}px`;
    }
  };

  document.addEventListener("pointermove", onMove, { passive: true });
  document.addEventListener("pointerdown", () => ring.classList.add("is-down"), { passive: true });
  document.addEventListener("pointerup", () => ring.classList.remove("is-down"), { passive: true });
  html.addEventListener("pointerleave", () => { dot.style.opacity = "0"; ring.style.opacity = "0"; html.classList.remove("ap-spot-on"); });
  html.addEventListener("pointerenter", () => { dot.style.opacity = "1"; ring.style.opacity = "1"; html.classList.add("ap-spot-on"); });
}

/** Every tap on something you can press sends out a small ring (saffron for mics). */
function pings() {
  if (reduced()) return;
  document.addEventListener("pointerdown", (e) => {
    const t = elementOf(e);
    const hit = t && t.closest("button, a, [role='button'], [role='tab'], [role='radio'], .c-row, .l-card");
    if (!hit || hit.disabled) return;
    const ping = make("span", `ap-ping${hit.closest(MIC) ? " is-mic" : ""}`);
    ping.style.left = `${e.clientX}px`;
    ping.style.top = `${e.clientY}px`;
    document.body.appendChild(ping);
    const drop = () => ping.remove();
    ping.addEventListener("animationend", drop, { once: true });
    setTimeout(drop, 1500);
  }, { passive: true });
}

/** The gradient line under the top bar shows how far down the page you are.
 *  The value goes on the top bar only (its ::after is the one reader): on <html> every element
 *  inherits it, so each scroll frame re-styled the whole page (F15 smoothness fix). */
function scrollLine() {
  let queued = false, shown = "";
  const paint = () => {
    queued = false;
    const bar = document.querySelector(".topbar");
    if (!bar) return;
    const max = document.documentElement.scrollHeight - window.innerHeight;
    const value = max > 8 ? clamp(window.scrollY / max).toFixed(3) : "0";
    if (value === shown && bar.style.getPropertyValue("--ap-scroll") === value) return;
    shown = value;
    bar.style.setProperty("--ap-scroll", value);
  };
  const queue = () => { if (!queued) { queued = true; requestAnimationFrame(paint); } };
  window.addEventListener("scroll", queue, { passive: true });
  window.addEventListener("resize", queue, { passive: true });
  return queue;
}

// ------------------------------------------------------------------ the mic pattern

const fields = new Set();
let loopId = 0, lastTime = 0, scrolledAt = 0;
// While the page scrolls the bars hold still (unless recording), so scrolling never waits on them.
window.addEventListener("scroll", () => { scrolledAt = performance.now(); }, { passive: true });

/** Average voice level of the recording pill (voice.js writes --lv on each bar from the analyser). */
function voiceLevel(card) {
  const bars = card.querySelectorAll("[data-wave] span");
  if (!bars.length) return 0.5;
  let sum = 0;
  bars.forEach((bar) => { sum += parseFloat(bar.style.getPropertyValue("--lv")) || 0; });
  return sum / bars.length;
}

function tick(now) {
  const dt = Math.min(0.05, (now - (lastTime || now)) / 1000);
  lastTime = now;
  let busy = false;   // any bar moved by JS this frame
  for (const f of fields) {
    if (!f.field.isConnected) { f.io.disconnect(); fields.delete(f); continue; }
    if (!f.visible || document.hidden) continue;
    const s = f.state;
    const recording = Boolean(f.card.querySelector(".mic-wrap.recording"));
    if (recording || f.live) busy = true;
    if (!recording && now - scrolledAt < 160) continue;
    // Idle (cursor away, not recording): hand the bars back to the CSS breathing, which runs on the GPU.
    if (!recording && s.want === 0 && s.near < 0.02 && s.level < 0.02) {
      if (f.live) idle(f);
      continue;
    }
    if (!f.live) { f.live = true; f.field.classList.add("is-live"); }
    s.time += dt;
    s.level += ((recording ? Math.max(0.35, voiceLevel(f.card)) : 0) - s.level) * 0.12;
    s.at += (s.target - s.at) * 0.08;
    s.near += (s.want - s.near) * 0.06;
    for (let i = 0; i < f.n; i += 1) {
      const pos = i / (f.n - 1);
      const bump = Math.exp(-((pos - s.at) ** 2) / 0.008) * s.near;
      const base = 0.42 + 0.18 * Math.sin(s.time * 1.5 + i * 0.32);
      const voice = s.level * (0.55 + 0.45 * Math.sin(s.time * 9 + i * 1.7)) * (1.2 - Math.abs(pos - 0.5) * 1.6);
      f.bars[i].style.transform = `scaleY(${Math.min(1.7, base + bump * 0.6 + voice).toFixed(3)})`;
      f.bars[i].style.opacity = (0.22 + bump * 0.5 + s.level * 0.38).toFixed(3);
    }
    f.field.style.transform = `translate3d(${((s.at - 0.5) * -40 * s.near).toFixed(1)}px, 0, 0)`;
  }
  if (!fields.size) { loopId = 0; return; }
  // Touch screens: nothing follows a cursor, so while no bar moves, look for a recording 4x a second
  // instead of waking the page every frame. (A recording starts the per-frame loop again.)
  if (!busy && !finePointer()) { loopId = setTimeout(() => { lastTime = 0; requestAnimationFrame(tick); }, 250); return; }
  loopId = requestAnimationFrame(tick);
}

/** Stop writing styles: the CSS animation (studio.css .mic-field:not(.is-live)) takes over. */
function idle(f) {
  f.live = false;
  f.state.near = 0;
  f.field.classList.remove("is-live");
  f.field.style.transform = "";
  for (const bar of f.bars) { bar.style.transform = ""; bar.style.opacity = ""; }
}

function bindField(field) {
  if (field.dataset.bound) return;
  field.dataset.bound = "1";
  if (reduced()) return;
  const card = field.parentElement;
  const f = { field, card, bars: Array.from(field.children), visible: true, live: false,
    state: { target: 0.5, at: 0.5, want: 0, near: 0, time: 0, level: 0 } };
  f.n = f.bars.length;
  f.bars.forEach((bar, i) => bar.style.setProperty("--i", String(i)));  // phase of the CSS idle wave
  card.addEventListener("pointermove", (e) => {
    // Mouse only: a finger scrolling over the card fires pointermove too, and woke the bars into
    // per-frame style writes for the whole scroll (the main cause of phone lag on Home).
    if (e.pointerType !== "mouse") return;
    const r = field.getBoundingClientRect();
    f.state.target = clamp((e.clientX - r.left) / r.width);
    f.state.want = 1;
  }, { passive: true });
  card.addEventListener("pointerleave", () => { f.state.want = 0; });
  f.io = new IntersectionObserver(([entry]) => { f.visible = entry.isIntersecting; });
  f.io.observe(field);
  fields.add(f);
  if (!loopId) { lastTime = 0; loopId = requestAnimationFrame(tick); }
}

// ------------------------------------------------------------------ wiring

let nudge = false;

/** New page content: wire its mic pattern, and after "Speak a listing" in the side console point at the mic. */
function onContent() {
  document.querySelectorAll("[data-mic-field]:not([data-bound])").forEach(bindField);
  if (!nudge) return;
  const wrap = document.querySelector(".big-mic");
  if (!wrap) return;
  nudge = false;
  wrap.scrollIntoView({ block: "center", behavior: reduced() ? "auto" : "smooth" });
  if (!reduced()) {
    wrap.classList.remove("ap-nudge");
    void wrap.offsetWidth;
    wrap.classList.add("ap-nudge");
  }
}

/** Start the studio layer once (main.js). */
export function startStudio() {
  pointerFx();
  pings();
  const queueScroll = scrollLine();
  let queued = false;
  const view = document.getElementById("view") || document.body;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; onContent(); queueScroll(); });
  }).observe(view, { childList: true, subtree: true });
  document.addEventListener("click", (e) => {
    const t = elementOf(e);
    if (t && t.closest("[data-side-cta]")) { nudge = true; setTimeout(onContent, 60); }
  });
  onContent();
}

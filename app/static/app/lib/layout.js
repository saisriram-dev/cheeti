// Desktop layout the broker can shape: the side console folds to an icon rail (button or "["), and the
// list | detail split (Listings, Clients, Network from 1200 px) gets a handle to drag wider or narrower,
// fold the list away and bring it back. Both are remembered on this device. Keyboard: the handle is a
// separator (arrows resize, Enter folds, Home resets); double-click also resets.

const html = document.documentElement;
const RAIL_KEY = "cheeti.rail";
const SPLIT_KEY = "cheeti.split";
const FOLD_KEY = "cheeti.split.fold";
const MIN = 300, MAX = 640, BASE = 400, STEP = 24;

const read = (key) => { try { return localStorage.getItem(key); } catch (_) { return null; } };
const write = (key, value) => { try { localStorage.setItem(key, value); } catch (_) { /* private mode */ } };
const clamp = (n) => Math.max(MIN, Math.min(MAX, Math.round(n)));
const typing = (el) => el instanceof Element && el.closest("input, textarea, select, [contenteditable='true']");

// ------------------------------------------------------------------ the rail

function paintRailButtons() {
  const rail = html.classList.contains("rail");
  for (const btn of document.querySelectorAll("[data-rail-toggle]")) {
    btn.setAttribute("aria-pressed", String(rail));
    btn.setAttribute("aria-label", rail ? "Expand the menu" : "Collapse the menu");
    btn.title = `${rail ? "Expand" : "Collapse"} menu  [`;
    const path = btn.querySelector("path:last-of-type");
    if (path) path.setAttribute("d", rail ? "M13.5 10l2 2-2 2" : "M16 10l-2 2 2 2");
  }
}

export function toggleRail(force) {
  const on = typeof force === "boolean" ? force : !html.classList.contains("rail");
  html.classList.toggle("rail", on);
  write(RAIL_KEY, on ? "1" : "0");
  paintRailButtons();
}

// ------------------------------------------------------------------ the split handle

let width = clamp(Number(read(SPLIT_KEY)) || BASE);
let folded = read(FOLD_KEY) === "1";

function paintSplit() {
  html.style.setProperty("--split-w", `${width}px`);
  html.classList.toggle("split-folded", folded);
  for (const h of document.querySelectorAll("[data-split-handle]")) {
    h.setAttribute("aria-valuenow", String(folded ? 0 : width));
    h.setAttribute("aria-label", folded ? "List hidden. Press Enter to show it" : "Resize the list. Arrows to resize, Enter to hide");
    const btn = h.querySelector("[data-split-fold]");
    if (btn) {
      btn.setAttribute("aria-label", folded ? "Show the list" : "Hide the list");
      btn.setAttribute("aria-expanded", String(!folded));
    }
  }
}

function setWidth(n, save = true) {
  width = clamp(n);
  if (save) write(SPLIT_KEY, String(width));
  paintSplit();
}

function setFold(on) {
  folded = on;
  write(FOLD_KEY, on ? "1" : "0");
  paintSplit();
}

const HANDLE = `
  <div class="split-handle" data-split-handle role="separator" aria-orientation="vertical" tabindex="0"
       aria-valuemin="${MIN}" aria-valuemax="${MAX}" aria-controls="split-master">
    <span class="split-grip" aria-hidden="true"><i></i><i></i><i></i></span>
    <button type="button" class="split-fold" data-split-fold tabindex="-1">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 7l-5 5 5 5"/></svg>
    </button>
  </div>`;

/** The router draws .split-view; put the handle in it once. */
function addHandle() {
  for (const view of document.querySelectorAll(".split-view:not([data-handled])")) {
    view.dataset.handled = "1";
    const master = view.querySelector(".split-master");
    if (master) master.id = "split-master";
    view.insertAdjacentHTML("beforeend", HANDLE);
  }
  paintSplit();
}

function dragFrom(handle, event) {
  if (event.button !== 0 || event.target.closest("[data-split-fold]")) return;
  const view = handle.closest(".split-view");
  if (!view) return;
  event.preventDefault();
  const left = view.getBoundingClientRect().left;
  if (folded) setFold(false);
  handle.setPointerCapture(event.pointerId);
  html.classList.add("is-resizing");
  let frame = 0, x = event.clientX;
  const move = (e) => {
    x = e.clientX;
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; setWidth(x - left, false); });
  };
  const up = () => {
    handle.removeEventListener("pointermove", move);
    html.classList.remove("is-resizing");
    write(SPLIT_KEY, String(width));
    if (x - left < MIN - 80) setFold(true);    // dragged far left: fold it away
  };
  handle.addEventListener("pointermove", move);
  handle.addEventListener("pointerup", up, { once: true });
  handle.addEventListener("pointercancel", up, { once: true });
}

function onKey(event) {
  const handle = event.target instanceof Element ? event.target.closest("[data-split-handle]") : null;
  if (handle) {
    const keys = { ArrowLeft: -STEP, ArrowRight: STEP };
    if (event.key in keys) { event.preventDefault(); if (folded) setFold(false); setWidth(width + keys[event.key]); }
    else if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setFold(!folded); }
    else if (event.key === "Home") { event.preventDefault(); setFold(false); setWidth(BASE); }
    return;
  }
  if (event.key === "[" && !event.metaKey && !event.ctrlKey && !event.altKey && !typing(event.target)
      && window.matchMedia("(min-width: 1024px)").matches && !document.querySelector(".sheet-wrap, .talk, .lock-screen")) {
    toggleRail();
  }
}

/** Wire the rail + split handle once (main.js). */
export function startLayout() {
  paintRailButtons();
  document.addEventListener("click", (event) => {
    const el = event.target instanceof Element ? event.target : null;
    if (!el) return;
    if (el.closest("[data-rail-toggle]")) toggleRail();
    else if (el.closest("[data-split-fold]")) setFold(!folded);
  });
  document.addEventListener("pointerdown", (event) => {
    const handle = event.target instanceof Element ? event.target.closest("[data-split-handle]") : null;
    if (handle) dragFrom(handle, event);
  });
  document.addEventListener("dblclick", (event) => {
    if (event.target instanceof Element && event.target.closest("[data-split-handle]") && !event.target.closest("[data-split-fold]")) {
      setFold(false);
      setWidth(BASE);
    }
  });
  document.addEventListener("keydown", onKey);
  const view = document.getElementById("view");
  if (view) new MutationObserver(() => { if (view.querySelector(".split-view:not([data-handled])")) addHandle(); }).observe(view, { childList: true });
  addHandle();
}

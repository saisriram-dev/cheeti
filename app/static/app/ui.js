// Small shared UI helpers: escaping, icons, formatting, toasts, sheets, states.
// Ported from the classic page (app.js) so both pages read the same.

import { emptyArt, fillRings, okCheck } from "./components/kit.js";

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

/** Escape text for HTML. */
export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

export const SVG = {
  pin: '<path d="M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z"/><circle cx="12" cy="10" r="2.5"/>',
  bed: '<path d="M3 18V7M3 13h18v5M21 15a3 3 0 0 0-3-3h-7v1"/><circle cx="7" cy="10.5" r="1.5"/>',
  home: '<path d="M4 11l8-7 8 7v9H4z"/><path d="M10 20v-5h4v5"/>',
  rupee: '<path d="M7 5h10M7 9h10M8 5c4 0 5.5 2 5.5 4S12 13 8 13l7 6"/>',
  area: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 9h3M9 4v3M20 15h-3M15 20v-3"/>',
  floor: '<path d="M12 4l8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4M4 16l8 4 8-4"/>',
  sofa: '<path d="M5 11V8a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v3"/><path d="M3 12a2 2 0 0 1 4 0v2h10v-2a2 2 0 0 1 4 0v5H3z"/><path d="M6 17v2M18 17v2"/>',
  compass: '<circle cx="12" cy="12" r="8"/><path d="M15 9l-2 4-4 2 2-4z"/>',
  car: '<path d="M5 16v-4l2-5h10l2 5v4z"/><path d="M5 12h14"/><circle cx="8" cy="16.5" r="1.5"/><circle cx="16" cy="16.5" r="1.5"/>',
  users: '<circle cx="9" cy="9" r="3"/><path d="M3 19c0-3 3-5 6-5s6 2 6 5"/><path d="M16 6.5a3 3 0 0 1 0 5M18 14c2 .7 3 2.5 3 5"/>',
  calendar: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
  user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c0-3.5 3-6 7-6s7 2.5 7 6"/>',
  note: '<path d="M6 4h9l3 3v13H6z"/><path d="M9 10h6M9 14h6"/>',
  tag: '<path d="M3 12V4h8l9 9-8 8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" stroke="none"/>',
  speaker: '<path d="M4 10v4h4l5 4V6L8 10z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/>',
  play: '<path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
  moon: '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/>',
  device: '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8 20h8M12 16.5V20"/>',
  chat: '<path d="M4.5 20l1.2-3.8A8 8 0 1 1 8.6 18.9z"/><path d="M9.2 8.8c-.3 2.8 2.7 5.8 5.6 5.5l.8-1.4-1.8-1-1 .8c-.8-.4-1.5-1.1-1.9-1.9l.8-1-1-1.8z"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
  share: '<path d="M12 3v12M7 8l5-5 5 5"/><path d="M5 13v6h14v-6"/>',
  group: '<circle cx="8" cy="9" r="2.5"/><circle cx="16" cy="9" r="2.5"/><path d="M3 18c0-2.5 2.2-4 5-4s5 1.5 5 4M11 18c0-2.5 2.2-4 5-4s5 1.5 5 4"/>',
  retry: '<path d="M4 12a8 8 0 1 0 2.3-5.6L4 8.7"/><path d="M4 4v4.7h4.7"/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.8"/><path d="M20.5 16l-5-5-8 8.5"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  undo: '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
  chev: '<path d="M9 5l7 7-7 7"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
  list: '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
  deals: '<path d="M3 12l4-4 4 3 5-5 5 4"/><path d="M3 19h18"/><path d="M16 6h5v5"/>',
  more: '<circle cx="5" cy="12" r="1.6" fill="currentColor"/><circle cx="12" cy="12" r="1.6" fill="currentColor"/><circle cx="19" cy="12" r="1.6" fill="currentColor"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
  inbox: '<path d="M4 13l2.5-8h11L20 13v6H4z"/><path d="M4 13h5l1 2h4l1-2h5"/>',
  bolt: '<path d="M13 3L5 14h6l-1 7 8-11h-6z"/>',
  ask: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/><path d="M9.5 9.2a1.7 1.7 0 1 1 2.3 1.6c-.6.3-.8.6-.8 1.2"/><circle cx="11" cy="13.9" r=".5" fill="currentColor"/>',
  shield: '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="M9 12l2 2 4-4"/>',
  network: '<circle cx="12" cy="5" r="2.2"/><circle cx="5" cy="18" r="2.2"/><circle cx="19" cy="18" r="2.2"/><path d="M11 7l-5 9M13 7l5 9M7.2 18h9.6"/>',
  stats: '<path d="M5 20V11M12 20V5M19 20v-6"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8"/>',
  logout: '<path d="M10 5H5v14h5"/><path d="M14 8l4 4-4 4M18 12H9"/>',
  swap: '<path d="M7 7h12l-3-3M17 17H5l3 3"/>',
  reset: '<path d="M4 12a8 8 0 1 0 2.3-5.6L4 8.7"/><path d="M4 4v4.7h4.7"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.5s-1 6-3.5 8.5c-2.5-2.5-3.5-5.5-3.5-8.5s1-6 3.5-8.5z"/>',
  talk: '<path d="M4 6h16v10H9l-5 4z"/><path d="M8 10h8M8 13h5"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M5 15v5h14v-5"/>',
  trash: '<path d="M5 7h14M10 11v6M14 11v6M7 7l1 13h8l1-13M9 7V4h6v3"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
};

export const FIELD_ICON = {
  deal: "tag", property_type: "home", bhk: "bed", locality: "pin", localities: "pin", rent: "rupee",
  price: "rupee", deposit: "rupee", maintenance: "rupee", budget: "rupee", area_sqft: "area",
  floor: "floor", furnishing: "sofa", facing: "compass", parking: "car", tenant: "users",
  available_from: "calendar", move_in: "calendar", owner_name: "user", name: "user", notes: "note",
};

export function icon(name, cls = "ico") {
  return `<svg viewBox="0 0 24 24" class="${cls}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${SVG[name] || ""}</svg>`;
}

// ------------------------------------------------------------------ formatting

export const CHOICES = {
  deal: [["rent", "For rent"], ["sale", "For sale"]],
  property_type: [["flat", "Flat"], ["independent house", "Independent house"], ["villa", "Villa"],
    ["plot", "Plot"], ["commercial", "Commercial"]],
  furnishing: [["full", "Fully furnished"], ["semi", "Semi-furnished"], ["unfurnished", "Unfurnished"]],
  parking: [["car", "Car parking"], ["bike", "Bike parking"], ["none", "No parking"]],
  tenant: [["family", "Family only"], ["bachelor", "Bachelors only"], ["any", "Family or bachelors"]],
  facing: [["east", "East"], ["west", "West"], ["north", "North"], ["south", "South"],
    ["north-east", "North-east"], ["north-west", "North-west"], ["south-east", "South-east"],
    ["south-west", "South-west"]],
};
export const MONEY_FIELDS = ["rent", "price", "deposit", "maintenance", "budget"];
export const NUMBER_FIELDS = ["bhk", "area_sqft", "floor", ...MONEY_FIELDS];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const AVATAR_COLOURS = ["#FF4A1C", "#FFB21E", "#E9A100", "#F3EDE3"];   // palette; initials are ink
export const STALE_DAYS = 14;

/** Indian grouping: 100000 -> "1,00,000". */
export function inr(n) {
  return Math.round(Number(n)).toLocaleString("en-IN");
}

/** Short money: 12000000 -> "1.2 Cr", 9500000 -> "95 L", 28000 -> "28,000". */
export function money(n) {
  const v = Number(n);
  if (v >= 1e7) return `${+(v / 1e7).toFixed(2)} Cr`;
  if (v >= 1e6) return `${+(v / 1e5).toFixed(1)} L`;
  return inr(v);
}

export function shortDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  return m ? `${+m[3]} ${MONTHS[+m[2] - 1]}` : null;
}

export function floorText(n) {
  if (n === null || n === undefined) return null;
  const v = +n;
  if (v === 0) return "Ground floor";
  const suffix = (v % 100 >= 10 && v % 100 <= 20) ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[v % 10] || "th");
  return `${v}${suffix} floor`;
}

export function choiceLabel(field, value) {
  const hit = (CHOICES[field] || []).find(([v]) => v === value);
  return hit ? hit[1] : value;
}

/** Human value for a field chip. */
export function display(field, value) {
  if (value === null || value === undefined || value === "" || (Array.isArray(value) && !value.length)) return null;
  if (MONEY_FIELDS.includes(field)) return `₹${money(value)}`;
  if (field === "bhk") return Array.isArray(value) ? `${value.join(" or ")}BHK` : `${value}BHK`;
  if (field === "area_sqft") return `${inr(value)} sq ft`;
  if (field === "floor") return floorText(value);
  if (field === "available_from" || field === "move_in") return shortDate(value);
  if (field === "localities") return value.join(", ");
  if (field === "facing") return `${choiceLabel(field, value)} facing`;
  if (CHOICES[field]) return choiceLabel(field, value);
  if (field === "name") return String(value).replace(/\s*\(sample\)/i, "");
  return String(value);
}

export function initials(name) {
  const clean = String(name || "?").replace(/\(.*?\)/g, "").trim();
  return clean.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
}

export function colourFor(name) {
  let h = 0;
  for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return AVATAR_COLOURS[h % AVATAR_COLOURS.length];
}

export function ms(n) {
  const v = Number(n) || 0;
  return v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${v} ms`;
}

export function plural(n, word) {
  const v = Number(n) || 0;
  return `${v} ${word}${v === 1 ? "" : "s"}`;
}

/** First name without "(sample)": "Priya (sample)" -> "Priya". */
export function firstName(name) {
  return String(display("name", name) || "").split(/\s+/)[0] || "";
}

/** "2BHK · Kondapur" + price line for a saved listing. */
export function listingSummary(L) {
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const type = (L.property_type || "flat") === "flat" ? "Flat" : choiceLabel("property_type", L.property_type);
  return {
    what: `${L.bhk ? `${L.bhk}BHK` : type} · ${L.locality || "Area?"}`,
    price: amount ? (sale ? `₹${money(amount)}` : `₹${inr(amount)}/month`) : (sale ? "Price not said" : "Rent not said"),
    deal: sale ? "For sale" : "For rent",
  };
}

// ------------------------------------------------------------------ freshness

/** Whole days from an ISO date (YYYY-MM-DD) to today on this device, or null. */
export function daysSince(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  if (!m) return null;
  const now = new Date();
  const then = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return Math.max(0, Math.round((Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) - then) / 864e5));
}

export function listedText(days) {
  if (days === null) return "";
  if (days === 0) return "Listed today";
  return days === 1 ? "Listed yesterday" : `Listed ${days} days ago`;
}

/** "Listed 3 days ago" + amber "16 days old — still free?", or "Rented" / "Sold". */
export function freshnessChips(L) {
  if (!L) return "";
  const days = daysSince(L.listed_on);
  if (L.status === "closed") return `<span class="pill-st ${L.deal === "sale" ? "pill-sold" : "pill-rented"}">${L.deal === "sale" ? "Sold" : "Rented"}</span>`;
  const listed = days === null ? "" : `<span class="tag ${days === 0 ? "tag-green" : ""}">${esc(listedText(days))}</span>`;
  const stale = days !== null && days > STALE_DAYS ? `<span class="tag tag-amber">${days} days old — still free?</span>` : "";
  return `${listed}${stale}`;
}

// ------------------------------------------------------------------ storage (never throws)

export function storageGet(key) {
  try { return window.localStorage.getItem(key); } catch (_) { return null; }
}

export function storageSet(key, value) {
  try { window.localStorage.setItem(key, value); } catch (_) { /* private mode: fine */ }
}

// ------------------------------------------------------------------ motion

export function reducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Score bars (and F13 score rings) start empty and fill to their score. */
export function fillBars(root = document) {
  fillRings(root);
  requestAnimationFrame(() => requestAnimationFrame(() => {
    $$(".score-fill[data-to]", root).forEach((bar, i) => {
      bar.style.transitionDelay = reducedMotion() ? "0ms" : `${120 + i * 90}ms`;
      bar.style.transition = reducedMotion() ? "none" : "transform 600ms var(--ease)";
      bar.style.transform = `scaleX(${bar.dataset.to})`;
      bar.removeAttribute("data-to");
    });
  }));
}

// ------------------------------------------------------------------ toasts + copy

/** Saved / Paid / Released and friends get the drawn success check. */
const SUCCESS = /^(saved|listing saved|paid|released|updated|added|marked|deal started|you're on|signed|logged out|renewal cancelled|copied|.* is in safesplit)/i;

/** Small confirmation above the tab bar. `href` adds a button that goes there. */
export function toast(message, { href = null, label = "Open", ok = null, download = null, ms = null } = {}) {
  const box = $("#toasts");
  if (!box) return;
  const good = ok === null ? SUCCESS.test(String(message || "")) : ok;
  const el = document.createElement("div");
  el.className = `toast${good ? " is-ok" : ""}`;
  el.setAttribute("role", "status");
  if (good) el.insertAdjacentHTML("afterbegin", okCheck());
  const text = document.createElement("span");
  text.textContent = message;
  el.appendChild(text);
  if (href) {
    const go = document.createElement("a");
    go.href = href;
    go.textContent = label;
    go.className = "toast-go";
    if (download) go.download = download;   // a blob: link that saves a file (lib/download.js)
    el.appendChild(go);
  }
  while (box.children.length > 2) box.firstElementChild.remove();
  box.appendChild(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 250); }, ms || (href ? 4500 : 2400));
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch (_) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); } catch (e) { /* nothing else to try */ }
    area.remove();
  }
  toast("Copied");
}

// ------------------------------------------------------------------ states

/** Empty state with an illustration and ONE clear action (a link or a button with data-action).
 *  art: listings | clients | network | deals | slip. */
export function emptyState({ eyebrow = "", say, sub = "", action = "", href = "", label = "", art = "slip" }) {
  const btn = label ? (href
    ? `<a href="${esc(href)}" class="btn-solid">${esc(label)}</a>`
    : `<button type="button" class="btn-solid" data-action="${esc(action)}">${esc(label)}</button>`) : "";
  return `
    <div class="guide empty">
      ${emptyArt(art)}
      ${eyebrow ? `<p class="eyebrow">${esc(eyebrow)}</p>` : ""}
      <p class="guide-say mt-1">${say}</p>
      ${sub ? `<p class="empty-sub">${esc(sub)}</p>` : ""}
      ${btn}
    </div>`;
}

/** Friendly error with Retry (data-action="retry"). */
export function errorState(message, { title = "That didn't go through", extra = "" } = {}) {
  return `
    <div class="guide" role="alert">
      <p class="eyebrow">${esc(title)}</p>
      <p class="guide-say">${esc(message)}</p>
      <div class="mt-5 flex flex-wrap gap-2">
        <button type="button" class="btn-solid" data-action="retry">${icon("retry", "w-4 h-4")} Retry</button>
        ${extra}
      </div>
    </div>`;
}

/** n skeleton cards. */
export function skeletonCards(n = 3, height = "h-32") {
  return Array.from({ length: n }, () => `<span class="sk ${height} w-full"></span>`).join("");
}

// ------------------------------------------------------------------ bottom sheet

let openSheet = null;

/** Open a sheet (dialog). Returns {el, close}. `onClose` runs once when it closes. */
export function sheet({ title, body, label = title, onClose = null }) {
  closeSheet();
  const root = $("#sheet-root");
  const back = document.activeElement;
  const wrap = document.createElement("div");
  wrap.className = "sheet-wrap";
  wrap.innerHTML = `
    <div class="sheet-back" data-sheet-close></div>
    <div class="sheet" role="dialog" aria-modal="true" aria-label="${esc(label)}" tabindex="-1">
      <div class="sheet-grip" data-sheet-grip aria-hidden="true"></div>
      <button type="button" class="icon-btn sheet-close" data-sheet-close aria-label="Close">${icon("close", "w-5 h-5")}</button>
      <h2 class="sheet-title pr-10">${esc(title)}</h2>
      <div class="sheet-body mt-3">${body}</div>
    </div>`;
  root.appendChild(wrap);
  const panel = $(".sheet", wrap);
  const close = () => {
    if (openSheet !== state) return;
    openSheet = null;
    document.removeEventListener("keydown", onKey, true);
    wrap.remove();
    if (onClose) onClose();
    if (back && back.focus && document.contains(back)) back.focus({ preventScroll: true });
  };
  const onKey = (event) => {
    if (event.key === "Escape") { event.preventDefault(); close(); return; }
    if (event.key !== "Tab") return;
    const items = $$('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])', panel)
      .filter((el) => !el.disabled && el.offsetParent !== null);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  };
  wrap.addEventListener("click", (event) => { if (event.target.closest("[data-sheet-close]")) close(); });
  document.addEventListener("keydown", onKey, true);
  dragToClose(panel, $("[data-sheet-grip]", panel), () => close());
  const state = { el: panel, close };
  openSheet = state;
  const focusMe = $("[autofocus]", panel) || panel;
  focusMe.focus({ preventScroll: true });
  return state;
}

/** Pull the grip down past 96 px (or flick it) and the sheet closes; less and it springs back. */
function dragToClose(panel, grip, close) {
  if (!grip) return;
  let start = null;
  const move = (event) => {
    if (!start) return;
    const dy = Math.max(0, event.clientY - start.y);
    panel.style.transform = `translateY(${dy}px)`;
  };
  const end = (event) => {
    if (!start) return;
    const dy = Math.max(0, event.clientY - start.y);
    const fast = dy / Math.max(1, performance.now() - start.t) > 0.6;
    start = null;
    panel.classList.remove("is-dragging");
    grip.releasePointerCapture?.(event.pointerId);
    if (dy > 96 || (fast && dy > 24)) { close(); return; }
    panel.classList.add("is-settling");
    panel.style.transform = "";
    setTimeout(() => panel.classList.remove("is-settling"), 220);
  };
  grip.addEventListener("pointerdown", (event) => {
    start = { y: event.clientY, t: performance.now() };
    panel.classList.add("is-dragging");
    panel.style.animation = "none";
    grip.setPointerCapture?.(event.pointerId);
  });
  grip.addEventListener("pointermove", move);
  grip.addEventListener("pointerup", end);
  grip.addEventListener("pointercancel", end);
}

export function closeSheet() {
  if (openSheet) openSheet.close();
}

/** "Are you sure?" sheet. Resolves true / false. */
export function confirmSheet({ title, text, yes = "Yes", no = "Cancel", danger = false }) {
  return new Promise((resolve) => {
    let answered = false;
    const s = sheet({
      title,
      body: `<p class="text-base text-slate-700">${esc(text)}</p>
        <div class="mt-5 grid grid-cols-2 gap-2">
          <button type="button" class="btn-outline" data-answer="no">${esc(no)}</button>
          <button type="button" class="${danger ? "btn-danger" : "btn-ink"}" data-answer="yes" autofocus>${esc(yes)}</button>
        </div>`,
      onClose: () => { if (!answered) resolve(false); },
    });
    s.el.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-answer]");
      if (!btn) return;
      answered = true;
      resolve(btn.dataset.answer === "yes");
      s.close();
    });
  });
}

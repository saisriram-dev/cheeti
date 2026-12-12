// F13 component kit: one look for buttons, status pills, avatars, list rows, money figures,
// score rings, empty-state art and the success check. Pages build markup with these instead of
// repeating look-alike HTML. Classes live in app.css (section 4); colours are palette tokens only.

import { colourFor, esc, icon, initials, inr, reducedMotion } from "../ui.js";

// ------------------------------------------------------------------ buttons

const BTN = { primary: "btn-solid", secondary: "btn-outline", ink: "btn-ink", ghost: "btn-ghost", danger: "btn-danger" };

/** A button or link. variant: primary | secondary | ink | ghost | danger; size: "" | sm | lg. */
export function btn({ label, variant = "primary", size = "", ico = "", href = "", action = "", attrs = "", full = false, cls = "" }) {
  const klass = [BTN[variant] || BTN.primary, size ? `btn-${size}` : "", full ? "w-full" : "", cls].filter(Boolean).join(" ");
  const inner = `${ico ? icon(ico, "w-4 h-4") : ""}<span>${esc(label)}</span>`;
  if (href) return `<a href="${esc(href)}" class="${klass}" ${attrs}>${inner}</a>`;
  return `<button type="button" class="${klass}" ${action ? `data-action="${esc(action)}"` : ""} ${attrs}>${inner}</button>`;
}

// ------------------------------------------------------------------ status pill

const PILL = {
  due: "pill-due", overdue: "pill-overdue", awaiting_payment: "pill-waiting", held: "pill-held", released: "pill-released",
  settled_direct: "pill-released", disputed: "pill-disputed", cancelled: "pill-closed", rented: "pill-rented", sold: "pill-sold",
  closed: "pill-closed", active: "pill-active", signed: "pill-released", draft: "pill-due",
};

/** <span class="pill-st pill-held">Held</span>. `status` picks the colour, `label` the words. */
export function statusPill(status, label = "") {
  const key = String(status || "").toLowerCase();
  const text = label || key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
  return `<span class="pill-st ${PILL[key] || "pill-waiting"}">${esc(text)}</span>`;
}

// ------------------------------------------------------------------ avatar

/** Initials on a palette colour. size: sm | md | lg. */
export function avatar(name, size = "md", label = "") {
  const cls = size === "md" ? "av" : `av av-${size}`;
  return `<span class="${cls}" style="background:${colourFor(name || "?")}" ${label ? `role="img" aria-label="${esc(label)}"` : 'aria-hidden="true"'}>${esc(initials(name))}</span>`;
}

// ------------------------------------------------------------------ list row

/** One row of a .rows / .menu list: icon, title, sub, an optional right side, chevron when it links. */
export function listRow({ href = "", action = "", ico = "", title, sub = "", end = "", tone = "", attrs = "", lead = "" }) {
  const front = lead || (ico ? `<span class="m-ico" aria-hidden="true">${icon(ico, "w-5 h-5")}</span>` : "");
  const inner = `${front}<span class="min-w-0 flex-1"><span class="block truncate-1" title="${esc(title)}">${esc(title)}</span>${sub ? `<span class="m-sub truncate-1" title="${esc(sub)}">${esc(sub)}</span>` : ""}</span>`
    + `${end ? `<span class="row-end">${end}</span>` : ""}${href || action ? `<span class="chev">${icon("chev", "w-5 h-5")}</span>` : ""}`;
  const cls = `row${tone ? ` tone-${tone}` : ""}`;
  if (href) return `<li><a href="${esc(href)}" class="${cls}" ${attrs}>${inner}</a></li>`;
  if (action) return `<li><button type="button" class="${cls}" data-action="${esc(action)}" ${attrs}>${inner}</button></li>`;
  return `<li><div class="${cls}" ${attrs}>${inner}</div></li>`;
}

// ------------------------------------------------------------------ money

const rupeeText = (n) => `₹${inr(Math.round(Number(n) || 0))}`;

/** A money figure that counts up from ₹0 (Indian grouping 1,23,456). `rupees` is whole rupees. */
export function moneyFig(rupees, { size = "", label = "", attrs = "" } = {}) {
  const n = Math.round(Number(rupees) || 0);
  return `<p class="money-fig${size ? ` ${size}` : ""}" data-money="${n}" ${attrs}>${rupeeText(n)}</p>${label ? `<p class="money-label">${esc(label)}</p>` : ""}`;
}

/** Count every [data-money] inside `root` up to its value (once). */
export function countMoney(root = document) {
  root.querySelectorAll("[data-money]").forEach((el) => {
    const to = Number(el.dataset.money) || 0;
    el.removeAttribute("data-money");
    countTo(el, to);
  });
}

/** Animate el's text from 0 to `to` (whole rupees) with an ease-out; instant under reduced motion. */
export function countTo(el, to, format = rupeeText, ms = 900) {
  const target = Math.round(Number(to) || 0);
  if (!el) return;
  if (reducedMotion() || !target) { el.textContent = format(target); return; }
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - start) / ms);
    el.textContent = format(target * (1 - Math.pow(1 - t, 3)));
    if (t < 1 && document.contains(el)) requestAnimationFrame(step);
  };
  el.textContent = format(0);
  requestAnimationFrame(step);
}

/** "₹13,020" (or "₹13,020.50") -> 13020 when whole, else null (then the text stays as it is). */
export function wholeRupees(text) {
  const m = /^₹([\d,]+)$/.exec(String(text || "").trim());
  return m ? Number(m[1].replace(/,/g, "")) : null;
}

// ------------------------------------------------------------------ score ring

/** A 0-100 score as a ring. Green 75+, saffron 50+, dust below. */
export function scoreRing(score, { size = "", label = "Match score" } = {}) {
  const v = Math.max(0, Math.min(100, Math.round(Number(score) || 0)));
  const r = 23;
  const len = 2 * Math.PI * r;
  const tone = v >= 75 ? "" : (v >= 50 ? " is-mid" : " is-low");
  const off = reducedMotion() ? len * (1 - v / 100) : len;
  return `<span class="ring-score${size ? ` ${size}` : ""}${tone}" role="img" aria-label="${esc(label)} ${v} out of 100">
    <svg viewBox="0 0 56 56" aria-hidden="true"><circle class="rs-track" cx="28" cy="28" r="${r}"/>
      <circle class="rs-fill" cx="28" cy="28" r="${r}" stroke-dasharray="${len.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}" data-ring="${(len * (1 - v / 100)).toFixed(1)}"/></svg>
    <b aria-hidden="true">${v}<small>%</small></b></span>`;
}

/** Fill every new ring inside `root` (next frame, so the stroke animates). */
export function fillRings(root = document) {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    root.querySelectorAll(".rs-fill[data-ring]").forEach((c, i) => {
      c.style.transitionDelay = reducedMotion() ? "0ms" : `${80 + i * 60}ms`;
      c.style.strokeDashoffset = c.dataset.ring;
      c.removeAttribute("data-ring");
    });
  }));
}

// ------------------------------------------------------------------ success check

/** The drawn check (Saved / Paid / Released). */
export function okCheck(big = false) {
  return `<svg class="ok-check${big ? " big" : ""}" viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="16"/><path d="M9.5 16.5l4.2 4.2L22.5 11.5"/></svg>`;
}

// ------------------------------------------------------------------ empty-state art

const ART = {
  listings: `<rect class="a-sunk" x="8" y="62" width="116" height="10" rx="5"/>
    <path class="a-paper" d="M30 64V30l22-16 22 16v34z"/><path class="a-line" d="M44 64V48h16v16"/>
    <path class="a-paper" d="M74 64V22h34v42z"/><path class="a-line" d="M82 32h6M94 32h6M82 42h6M94 42h6M82 52h6M94 52h6"/>
    <circle class="a-tomato" cx="108" cy="18" r="7"/><circle class="a-saffron" cx="22" cy="20" r="4"/>`,
  clients: `<rect class="a-sunk" x="8" y="66" width="116" height="8" rx="4"/>
    <circle class="a-paper" cx="48" cy="30" r="13"/><path class="a-paper" d="M24 66c0-14 10-22 24-22s24 8 24 22z"/>
    <circle class="a-blush" cx="88" cy="34" r="11"/><path class="a-line" d="M70 66c2-11 9-17 18-17s16 6 18 17"/>
    <circle class="a-saffron" cx="108" cy="14" r="5"/><path class="a-line" d="M100 14h-8M108 6v-0"/>`,
  network: `<path class="a-line" d="M34 52l32-30 32 30M34 52h64" stroke-dasharray="4 5"/>
    <circle class="a-paper" cx="66" cy="22" r="12"/><circle class="a-paper" cx="34" cy="54" r="12"/><circle class="a-paper" cx="98" cy="54" r="12"/>
    <rect class="a-tomato" x="58" y="58" width="16" height="13" rx="3"/><path class="a-line" d="M61 58v-4a5 5 0 0 1 10 0v4"/>
    <circle class="a-saffron" cx="66" cy="22" r="4"/>`,
  deals: `<rect class="a-sunk" x="8" y="66" width="116" height="8" rx="4"/>
    <rect class="a-paper" x="20" y="44" width="18" height="22" rx="3"/><rect class="a-paper" x="46" y="32" width="18" height="34" rx="3"/>
    <rect class="a-paper" x="72" y="20" width="18" height="46" rx="3"/><path class="a-line" d="M22 30l24-10 22 6 30-18"/>
    <circle class="a-leaf" cx="98" cy="8" r="5"/><circle class="a-saffron" cx="110" cy="40" r="9"/><path class="a-line" d="M107 40h6M110 37v6"/>`,
  slip: `<path class="a-paper" d="M32 8h68v62l-6-4-6 4-6-4-6 4-6-4-6 4-6-4-6 4-6-4-6 4-6-4z"/>
    <path class="a-line" d="M44 24h44M44 36h44M44 48h28"/><circle class="a-tomato" cx="92" cy="52" r="7"/><circle class="a-saffron" cx="20" cy="16" r="4"/>`,
};

/** A small inline illustration for an empty state: listings | clients | network | deals | slip. */
export function emptyArt(kind = "slip") {
  return `<svg class="empty-art" viewBox="0 0 132 80" aria-hidden="true">${ART[kind] || ART.slip}</svg>`;
}

// ------------------------------------------------------------------ haptics

/** A 10 ms tap on phones that support it (never under reduced motion). */
export function buzz() {
  try { if (navigator.vibrate && !reducedMotion()) navigator.vibrate(10); } catch (_) { /* not allowed: fine */ }
}

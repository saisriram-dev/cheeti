// Cheeti front end: vanilla JS, no build step.
// A voice note (or typed text) turns into a verified "chit", matched to clients.
"use strict";

// ------------------------------------------------------------------ constants

const DEMO_BADGE = "Demo";
const LIVE_BADGE = "Live · Sarvam";
const DEMO_HINT = "Demo mode · browser voice + saved samples. Add a Sarvam key in .env for Telugu voice.";
const LIVE_HINT = "Live · Sarvam voice — tap the mic, speak, tap again to send";
const NO_VOICE = "Voice needs Chrome or Edge — type below or try a sample";
const MAX_LISTEN_MS = 20000;       // safety: recording always stops after 20 s
const SILENCE_MS = 2000;           // stop after 2 s of silence once something was said
const MAX_RESTARTS = 1;            // if it ends by itself before any words, restart once
const STOP_GRACE_MS = 1500;        // after "stop", wait this long for the last words
const REQUEST_TIMEOUT_MS = 20000;  // safety: a request that hangs becomes an error card
const VOICE_ERRORS = {
  empty: "Didn't hear anything, tap the mic and try again",
  "no-speech": "Didn't hear anything, tap the mic and try again",
  "not-allowed": "Allow the microphone (lock icon next to the address)",
  "service-not-allowed": "Allow the microphone (lock icon next to the address)",
  network: "Browser voice needs Chrome + internet. Try Chrome, a sample, or type below",
  "audio-capture": "No microphone found. Plug one in, try a sample, or type below",
  "language-not-supported": "Browser voice needs Chrome + internet. Try Chrome, a sample, or type below",
  start: "Couldn't start the mic. Try a sample, or type below",
};
// Live mode (Sarvam): recordings go to the server instead of browser speech recognition.
const LIVE_MAX_MS = 60000;         // safety: a live recording always stops (and sends) after 60 s
const MIN_NOTE_MS = 600;           // shorter than this counts as "didn't hear anything"
const VOICE_UPLOAD_MS = 30000;     // request timeout for /api/stt and one voice note ...
const PER_NOTE_MS = 15000;         // ... plus this much per extra note
const MAX_NOTES = 10;
const MAX_NOTE_BYTES = 25 * 1024 * 1024;
const AUDIO_NAME = /\.(m4a|mp4|aac|webm|ogg|oga|opus|mp3|wav|flac|amr)$/i;
const LIVE_ERRORS = {
  busy: "Your microphone is busy in another app. Close it, or try a sample",
  unsupported: "This browser can't record audio. Try Chrome, a sample, or type below",
};
// Errors that end the session at once (no restart).
const FATAL_VOICE_ERRORS = ["not-allowed", "service-not-allowed", "network", "audio-capture",
  "language-not-supported", "bad-grammar"];

const CHOICES = {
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
const MONEY_FIELDS = ["rent", "price", "deposit", "maintenance", "budget"];
const NUMBER_FIELDS = ["bhk", "area_sqft", "floor", ...MONEY_FIELDS];
const LISTING_KEYS = ["deal", "property_type", "bhk", "locality", "area_sqft", "floor", "rent", "price",
  "deposit", "maintenance", "furnishing", "facing", "parking", "tenant", "available_from",
  "owner_name", "notes"];
const AVATAR_COLOURS = ["#FF4A1C", "#FFB21E", "#E9A100", "#F3EDE3"];   // palette; initials are ink
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const STALE_DAYS = 14;
// The big mic always speaks a listing; "Find for a client" and "My inventory" have their own mics.
const MIC_TEXT = { title: "Speak a property", aria: "Start speaking a property" };
// Workspace tabs (deep links #new #ask #inbox #inventory).
const TABS = ["new", "ask", "inbox", "inventory"];
const COACH_KEY = "cheeti.coach.v1";

const SVG = {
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
};
const FIELD_ICON = {
  deal: "tag", property_type: "home", bhk: "bed", locality: "pin", localities: "pin", rent: "rupee",
  price: "rupee", deposit: "rupee", maintenance: "rupee", budget: "rupee", area_sqft: "area",
  floor: "floor", furnishing: "sofa", facing: "compass", parking: "car", tenant: "users",
  available_from: "calendar", move_in: "calendar", owner_name: "user", name: "user", notes: "note",
};

// ------------------------------------------------------------------ state

const state = {
  health: null,
  tab: "new",               // open workspace tab
  sent: false,              // the broker sent / copied the open listing (step 3 done)
  heroVisible: true,        // phone mic bar hides while the hero is on screen
  micVisible: false,        // ... and while the big mic is on screen
  result: null,             // last RESULT
  via: "voice note",        // how the current chit was made
  editing: null,            // field being edited inline
  lastAction: null,         // for Retry
  localities: [],           // names, learned from red chips
  samples: [],
  busy: false,
  epoch: 0,                 // bumps when results are closed; late responses are ignored
  batch: null,             // several uploaded voice notes: one RESULT (or {error}) each
  batchIndex: 0,
  hearing: false,           // Sarvam read-back is loading
  ask: null,                // last "Ask your inventory" RESULT (kind=requirement)
  askEpoch: 0,              // bumps when the Ask card is cleared; late responses are ignored
  askRetry: null,           // Retry for the Ask card
  autoplay: false,          // play the sample's recording once its card is drawn
  lastCommand: "",          // last inventory update text (an option button resends it with an id)
  updateRetry: null,        // Retry for the update card
  brief: null,              // last /api/brief
  update: null,             // last /api/command answer shown in the update card
  listings: [],             // last /api/listings (for share cards from "My listings")
  inbox: null,              // last INBOX RESULT (group chat import)
  inboxEpoch: 0,            // bumps when the inbox is closed; late responses are ignored
  inboxBusy: false,
  inboxRetry: null,         // Retry for the inbox card
};

// ------------------------------------------------------------------ small helpers

const $ = (sel, root = document) => root.querySelector(sel);

/** Escape text for HTML. */
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function icon(name, cls = "ico") {
  return `<svg viewBox="0 0 24 24" class="${cls}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${SVG[name] || ""}</svg>`;
}

/** Indian grouping: 100000 -> "1,00,000". */
function inr(n) {
  return Math.round(Number(n)).toLocaleString("en-IN");
}

/** Short money: 12000000 -> "1.2 Cr", 9500000 -> "95 L", 28000 -> "28,000". */
function money(n) {
  const v = Number(n);
  if (v >= 1e7) return `${+(v / 1e7).toFixed(2)} Cr`;
  if (v >= 1e6) return `${+(v / 1e5).toFixed(1)} L`;
  return inr(v);
}

function shortDate(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  return m ? `${+m[3]} ${MONTHS[+m[2] - 1]}` : null;
}

function floorText(n) {
  if (n === null || n === undefined) return null;
  if (+n === 0) return "Ground floor";
  const v = +n;
  const suffix = (v % 100 >= 10 && v % 100 <= 20) ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[v % 10] || "th");
  return `${v}${suffix} floor`;
}

function choiceLabel(field, value) {
  const hit = (CHOICES[field] || []).find(([v]) => v === value);
  return hit ? hit[1] : value;
}

/** Human value for a field chip. */
function display(field, value) {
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

function initials(name) {
  const clean = String(name || "?").replace(/\(.*?\)/g, "").trim();
  return clean.split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";
}

function colourFor(name) {
  let h = 0;
  for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return AVATAR_COLOURS[h % AVATAR_COLOURS.length];
}

function ms(n) {
  const v = Number(n) || 0;
  return v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${v} ms`;
}

function friendly(message) {
  if (typeof message === "string" && message && message.length < 160) return message;
  return "Something went wrong. Try a sample.";
}

/** fetch JSON with a timeout (20 s default); never throws. Returns {ok, data, error}.
 *  `form` sends FormData (uploads) instead of a JSON body. */
async function api(path, { method = "GET", body, form, timeout = REQUEST_TIMEOUT_MS } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const opts = { method, headers: {}, signal: controller.signal };
    if (form) {
      opts.body = form;
    } else if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    let data = null;
    try { data = await res.json(); } catch (_) { data = null; }
    if (!res.ok) return { ok: false, error: friendly(data && data.error) };
    return { ok: true, data };
  } catch (err) {
    console.warn("Request failed", path, err);
    if (err && err.name === "AbortError") {
      return { ok: false, error: "Cheeti took too long to answer. Try again, or try a sample." };
    }
    return { ok: false, error: "Can't reach Cheeti right now. Check the server and retry." };
  } finally {
    clearTimeout(timer);
  }
}

// ------------------------------------------------------------------ toasts + copy

/** Small confirmation at the bottom. `tab` adds a button that opens that workspace tab. */
function toast(message, { tab = null, label = "Open" } = {}) {
  const box = $("#toasts");
  const el = document.createElement("div");
  el.className = "toast";
  el.setAttribute("role", "status");
  const text = document.createElement("span");
  text.textContent = message;
  el.appendChild(text);
  if (tab) {
    const go = document.createElement("button");
    go.type = "button";
    go.dataset.action = "goto-tab";
    go.dataset.tab = tab;
    go.textContent = label;
    el.appendChild(go);
  }
  while (box.children.length > 2) box.firstElementChild.remove();
  box.appendChild(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 250); }, tab ? 4500 : 2200);
}

async function copyText(text) {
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
    try { document.execCommand("copy"); } catch (e) { console.warn(e); }
    area.remove();
  }
  toast("Copied");
}

// ------------------------------------------------------------------ empty / loading / error states

/** A small paper slip drawing for empty states. */
const SLIP_DRAWING = `
  <svg viewBox="0 0 120 84" class="w-24 h-16 mx-auto text-slate-400" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
    <path d="M18 10h84v62l-7-4-7 4-7-4-7 4-7-4-7 4-7-4-7 4-7-4-7 4-7-4z"/>
    <path d="M30 28h44M30 40h60M30 52h34"/><circle cx="88" cy="54" r="6" fill="#FF4A1C" stroke="none"/>
  </svg>`;

/** Section heading inside the story card: "01 What we heard". */
function secLabel(n, text, side = "") {
  return `<h3 class="sec-label"><span class="n" aria-hidden="true">0${n}</span>${esc(text)}${side ? `<span class="side">${side}</span>` : ""}</h3>`;
}

/** Before anything is spoken: what to say, a ghost listing, and one obvious button. */
function emptyChit() {
  return `
    <div class="guide" id="guide">
      <p class="eyebrow">Nothing spoken yet</p>
      <p class="guide-say">Tap the mic and say something like: <q>Kondapur lo 2BHK, rent 28 thousand, family only</q></p>
      <div class="ghost" aria-hidden="true">
        <p class="g-title">2BHK · Kondapur <span class="font-sans text-base font-semibold">₹28,000/month</span></p>
        <div class="g-chips">
          <span class="g-chip">✓ Rent ₹28,000</span><span class="g-chip">✓ Family only</span>
          <span class="g-chip">✓ Kondapur</span><span class="g-chip y">Deposit missing — say it</span>
        </div>
        <div class="g-row"><span>Clients who fit:</span><span class="g-pill">Priya (sample) · 90</span><span class="g-pill">Ravi (sample) · 75</span></div>
        <div class="g-row" id="ghost-send"><span>Send:</span><span class="g-pill">Send to Priya on WhatsApp</span><span class="g-pill">Post to broker group</span></div>
      </div>
      <div class="mt-6 flex flex-wrap gap-2">
        <button type="button" class="btn-solid" data-action="sample" data-id="s1">${icon("speaker", "w-4 h-4")} Play a sample</button>
        <button type="button" class="btn-outline" data-action="focus-type">Type it instead</button>
      </div>
    </div>`;
}

function chitSkeleton() {
  const chips = Array.from({ length: 6 }, () => '<span class="sk h-14"></span>').join("");
  return `
    <div class="story-card" aria-busy="true" aria-label="Making your listing">
      <span class="sk h-4 w-28"></span>
      <div class="story-sec">${secLabel(1, "What we heard")}<span class="sk h-16 w-full mt-3"></span></div>
      <div class="story-sec">${secLabel(2, "The listing")}
        <div class="flex justify-between gap-4 mt-3"><span class="sk h-10 w-1/2"></span><span class="sk h-10 w-28"></span></div>
        <div class="chips">${chips}</div>
      </div>
    </div>`;
}

function matchesSkeleton() {
  const row = '<div class="flex gap-3 items-center py-3"><span class="sk w-11 h-11 rounded-full"></span><div class="flex-1"><span class="sk h-4 w-1/2"></span><span class="sk h-3 w-3/4 mt-2"></span></div><span class="sk w-14 h-8"></span></div>';
  return `<div class="story-tail"><div class="story-sec">${secLabel(3, "Clients who fit")}${row}${row}</div></div>`;
}

function errorCard(message) {
  return `
    <div class="guide" role="alert">
      <p class="eyebrow">That didn't go through</p>
      <p class="guide-say">${esc(message)}</p>
      <div class="mt-5 flex flex-wrap gap-2">
        <button type="button" class="btn-solid" data-action="retry">${icon("retry", "w-4 h-4")} Retry</button>
        <button type="button" class="btn-outline" data-action="sample" data-id="s1">Try a sample</button>
      </div>
    </div>`;
}

/** The second half of the story card (clients + send) is hidden until there is a listing. */
function showTail(on) {
  $("#matches-card").hidden = !on;
  $("#story").classList.toggle("solo", !on);
}

function showLoading() {
  $("#result-card").innerHTML = chitSkeleton();
  $("#matches-card").innerHTML = matchesSkeleton();
  showTail(true);
  updateSteps("working");
}

function showError(message) {
  $("#result-card").innerHTML = errorCard(message);
  showTail(false);
  updateSteps();
}

// ------------------------------------------------------------------ the chit

function splitQuestion(q) {
  const [en, te] = String(q || "").split(" / ");
  return { en: en || "", te: te || "" };
}

function checkQuestion(result, field) {
  const check = (result.checks || []).find((c) => c.field === field);
  return check ? check.question : null;
}

function editorHTML(field, value, { autofocus = false, cancel = true } = {}) {
  let control;
  const id = `fix-${field}`;
  if (CHOICES[field]) {
    const opts = CHOICES[field].map(([v, label]) =>
      `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(label)}</option>`).join("");
    control = `<select id="${id}" name="value" class="field flex-1 min-w-0 !h-11 !py-0 !rounded-xl !text-sm"><option value="">Choose…</option>${opts}</select>`;
  } else if (field === "available_from") {
    control = `<input id="${id}" name="value" type="date" value="${esc(value || "")}" class="field flex-1 min-w-0 !h-11 !py-0 !rounded-xl !text-sm">`;
  } else if (field === "locality") {
    const list = state.localities.length ? `list="loc-list"` : "";
    control = `<input id="${id}" name="value" type="text" ${list} value="${esc(value || "")}" placeholder="Area name" class="field flex-1 min-w-0 !h-11 !py-0 !rounded-xl !text-sm">`;
  } else {
    const numeric = NUMBER_FIELDS.includes(field);
    const placeholder = MONEY_FIELDS.includes(field) ? "e.g. 28000 or 28k" : (numeric ? "Number" : "Type it");
    control = `<input id="${id}" name="value" type="text" ${numeric ? 'inputmode="numeric"' : ""} value="${esc(value ?? "")}" placeholder="${placeholder}" class="field flex-1 min-w-0 !h-11 !py-0 !rounded-xl !text-sm">`;
  }
  return `
    <form class="fix-form mt-2 flex gap-1.5" data-field="${esc(field)}">
      <label for="${id}" class="sr-only">New value</label>
      ${control}
      <button type="submit" class="btn-ink !px-4 !min-h-[44px]">Save</button>
      ${cancel ? `<button type="button" class="icon-btn flex-none" data-action="cancel-edit" aria-label="Cancel">${icon("close", "w-5 h-5")}</button>` : ""}
    </form>
    ${autofocus ? '<span data-autofocus hidden></span>' : ""}`;
}

function chipHTML(result, f, i, opts) {
  const editable = result.kind === "listing";
  const changed = opts.changed || {};
  const isChanged = Object.prototype.hasOwnProperty.call(changed, f.name);
  const classes = ["chip", `st-${f.status}`];
  const delay = `--d:${i * 50}ms`;
  if (opts.fresh) classes.push("chip-in");
  if (isChanged) classes.push("flash");
  const wide = ["notes", "locality", "localities"].includes(f.name) || f.status === "yellow" || f.status === "red"
    || state.editing === f.name ? "col-span-2" : "";
  const shown = display(f.name, f.value);
  const old = isChanged ? `<s class="old text-xs">${esc(changed[f.name] || "not said")}</s>` : "";
  let body;

  if (editable && state.editing === f.name) {
    body = `<p class="chip-value">${esc(shown || "")}</p>${editorHTML(f.name, f.value, { autofocus: true })}`;
  } else if (f.status === "yellow") {
    const q = splitQuestion(checkQuestion(result, f.name) || f.question);
    const disagree = Boolean(checkQuestion(result, f.name));
    const ask = editable ? "say it or type it" : "ask the client";
    const todo = disagree ? `Check the ${f.label.toLowerCase()} — two numbers were heard`
      : f.check ? `Check: ${f.check.replace(/ — check it$/, "")}`
      : (shown ? `${f.label} not said — ${ask}` : `${f.label} missing — ${ask}`);
    body = `
      <p class="chip-todo">${esc(todo)}</p>
      ${shown ? `<p class="chip-value mt-0.5">${disagree || f.check ? "Kept" : "Guessed"}: ${esc(shown)}${old}</p>` : ""}
      <p class="chip-q mt-0.5">${esc(q.en)}${q.te ? ` · <span>${esc(q.te)}</span>` : ""}</p>
      ${editable ? editorHTML(f.name, f.value, { cancel: false }) : ""}`;
  } else if (f.status === "red") {
    const options = (f.options || state.localities).map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join("");
    const q = splitQuestion(f.question);
    body = `
      <p class="chip-todo">Area not recognised — pick it below</p>
      <p class="chip-q mt-0.5">${esc(q.en)}${q.te ? ` · ${esc(q.te)}` : ""}</p>
      ${editable ? `<label class="sr-only" for="loc-pick-${i}">Pick the area</label>
        <select id="loc-pick-${i}" data-fix="${esc(f.name)}" class="field mt-2 !h-11 !py-0 !rounded-xl !text-sm !border-brick">
          <option value="">Pick the area…</option>${options}</select>` : ""}
      ${editable && f.heard ? `<button type="button" class="btn-outline btn-sm mt-2" data-action="add-area" data-name="${esc(f.heard)}">${icon("plus", "w-4 h-4")} ${esc(f.add_label)}</button>` : ""}`;
  } else if (f.status === "grey") {
    body = editable
      ? `<button type="button" class="tap w-full text-left text-sm text-slate-500" data-action="edit" data-field="${esc(f.name)}" aria-label="Add ${esc(f.label)}">Not said · <span class="font-semibold text-ink underline underline-offset-2">Add</span></button>`
      : `<p class="text-sm text-slate-500">Not said</p>`;
  } else {
    body = editable
      ? `<button type="button" class="tap w-full text-left chip-value truncate" data-action="edit" data-field="${esc(f.name)}" aria-label="Change ${esc(f.label)}: ${esc(shown)}">${esc(shown)}${old}</button>`
      : `<p class="chip-value truncate">${esc(shown)}</p>`;
  }
  return `
    <div class="${classes.join(" ")} ${wide}" style="${delay}" data-chip="${esc(f.name)}">
      <div class="chip-label">${icon(FIELD_ICON[f.name] || "note")}<span class="truncate">${esc(f.label)}</span></div>
      <div class="mt-1 min-w-0">${body}</div>
    </div>`;
}

function heardHTML(text, heard) {
  let out = "";
  let pos = 0;
  for (const h of heard || []) {
    const at = text.indexOf(h.text, pos);
    if (at < 0) continue;
    const tip = `${h.text} → ${h.means ?? h.value}`;
    out += esc(text.slice(pos, at));
    out += `<span class="heard" tabindex="0" data-tip="${esc(tip)}" aria-label="${esc(tip)}">${esc(h.text)}</span>`;
    pos = at + h.text.length;
  }
  return out + esc(text.slice(pos));
}

function transcriptHTML(r) {
  const original = r.transcript_original || "";
  const english = r.transcript_en || "";
  const sameLine = original.trim() === english.trim();
  const autoplay = state.autoplay && r.source === "sample" ? "data-autoplay" : "";
  const audio = r.audio_url
    ? `<audio controls preload="none" ${autoplay} src="${esc(r.audio_url)}" class="w-full mt-1 mb-2 h-10" aria-label="Play the voice note"></audio>` : "";
  return `
    <div class="transcript">
      ${r.source === "sample" ? '<p class="mb-2"><span class="demo-tag">Demo: saved transcript</span></p>' : ""}
      ${audio}
      <p class="orig">${heardHTML(original, r.heard)}</p>
      ${sameLine ? "" : `<p class="en">${esc(english)}</p>`}
    </div>`;
}

function timingHTML(t) {
  const chips = [["Speech", t.stt], ["Read", t.parse], ["Match", t.match], ["Total", t.total]];
  if (t.convert !== undefined) chips.unshift(["Audio", t.convert]);
  return `<div class="timings" aria-label="Timings">
    ${chips.map(([k, v]) => `<span>${k} <b>${ms(v)}</b></span>`).join("")}
  </div>`;
}

function headline(r) {
  if (r.kind === "requirement") {
    const q = r.requirement;
    const bhk = q.bhk && q.bhk.length ? `${q.bhk.join(" or ")}BHK` : "Any BHK";
    const where = q.localities && q.localities.length ? q.localities.join(" / ") : "Any area";
    const big = q.budget ? `₹${money(q.budget)}` : "Budget?";
    const small = q.budget ? (q.deal === "sale" ? "budget" : "/month budget") : "";
    const who = q.name ? `Client · ${display("name", q.name)}` : "Client requirement";
    return { title: `${bhk} · ${where}`, pill: who, big, small, amount: q.budget };
  }
  const L = r.listing;
  const type = (L.property_type || "flat") === "flat" ? "Flat" : choiceLabel("property_type", L.property_type);
  const title = `${L.bhk ? `${L.bhk}BHK` : type} · ${L.locality || "Area?"}`;
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const big = amount ? (sale ? `₹${money(amount)}` : `₹${inr(amount)}`) : (sale ? "Price?" : "Rent?");
  return { title, pill: sale ? "For sale" : "For rent", big, small: !sale && amount ? "/month" : "", amount };
}

/** data-count attribute for the big number (count-up), only for plain rupee amounts. */
function countAttr(h) {
  const n = Number(h.amount);
  return n > 0 && n < 1e6 && h.big === `₹${inr(n)}` ? `data-count="${n}"` : "";
}

function chitHTML(r, opts) {
  const h = headline(r);
  const fields = r.fields || [];
  const greens = fields.filter((f) => f.status === "green").length;
  const isListing = r.kind === "listing";
  const chips = fields.map((f, i) => chipHTML(r, f, i, opts)).join("");
  const todo = fields.filter((f) => f.status === "yellow" || f.status === "red").length;
  const readback = r.readback ? `
    <p class="readback">“${esc(mainReadback(r))}”</p>
    ${r.readback.en && r.readback.en !== r.readback.te ? `<p class="readback-en">${esc(r.readback.en)}</p>` : ""}` : "";
  const todoLine = isListing ? `
    <p class="todo-line ${todo ? "" : "ok"}"><span class="dot" aria-hidden="true"></span>${todo
      ? `${todo} thing${todo === 1 ? "" : "s"} to check — fix ${todo === 1 ? "it" : "them"} below, by voice or typing`
      : "All the must-have details are here. Ready to send."}</p>` : "";
  const fixBox = isListing ? `
    <form id="fix-text-form" class="mt-3 flex gap-2">
      <label for="fix-text" class="sr-only">Type a fix</label>
      <input id="fix-text" type="text" class="field flex-1 min-w-0 !h-12 !py-0 !rounded-full !text-sm"
             placeholder="Type a fix, e.g. rent 27 thousand">
      <button type="submit" class="btn-outline">Fix it</button>
    </form>` : "";
  const idTag = (r.id ? `<span class="id-tag">${esc(r.id)}</span>` : "") + (isListing ? freshnessChips(r.listing) : "");
  const newLabel = isListing ? "New listing" : "New search";
  return `
    <article class="story-card" data-story aria-label="${esc(h.title)}">
      <div class="story-top">
        <div class="flex flex-wrap items-center gap-2 min-w-0">
          <span class="pill">${esc(h.pill)}</span>
          ${idTag}
        </div>
        <div class="flex items-center gap-1">
          <button type="button" class="btn-link !px-2" data-action="new-listing">${icon("plus", "w-4 h-4 inline -mt-0.5")} ${newLabel}</button>
          <button type="button" class="icon-btn" data-action="close-result" aria-label="Close this ${isListing ? "listing" : "search"}">${icon("close", "w-5 h-5")}</button>
        </div>
      </div>

      <section id="sec-heard" class="story-sec" aria-label="What we heard">
        ${secLabel(1, "What we heard", esc(ms((r.timings_ms || {}).total)))}
        ${transcriptHTML(r)}
        ${timingHTML(r.timings_ms || {})}
      </section>

      <section id="sec-listing" class="story-sec" aria-label="The listing">
        ${secLabel(2, "The listing", `<span class="stamp">✓ ${greens} field${greens === 1 ? "" : "s"} from 1 ${esc(state.via)}</span>`)}
        <div class="mt-4 flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
          <h2 class="big-title min-w-0">${esc(h.title)}</h2>
          <p class="big-amount flex-none"><span ${opts.fresh ? countAttr(h) : ""}>${esc(h.big)}</span>${h.small ? `<span class="font-sans text-sm font-medium text-slate-500 tracking-normal">${esc(h.small)}</span>` : ""}</p>
        </div>
        ${readback}
        ${todoLine}
        <div class="chips">${chips}</div>
        <div class="actions">
          <button type="button" class="btn-outline" data-action="hear" aria-label="Hear the read-back">${icon("speaker", "w-4 h-4")} <span>Hear it</span></button>
          ${isListing ? `<button type="button" id="say-fix" class="btn-outline" data-action="say-fix" aria-pressed="false" aria-label="Say a fix">${icon("mic", "w-4 h-4")} <span>Say a fix</span></button>` : ""}
        </div>
        ${fixBox}
        <div id="chit-alert"></div>
      </section>
    </article>`;
}

/** Friendly error inside the chit (Say a fix / Type a fix), keeping the chit visible. */
function showChitAlert(message, retryAction = "say-fix") {
  const slot = $("#chit-alert");
  if (!slot) { showError(message); return; }
  slot.innerHTML = `
    <div class="mt-3 rounded-xl border border-slate-200 bg-paper p-3" role="alert">
      <p class="text-sm font-semibold">That fix didn't go through</p>
      <p class="text-sm text-slate-600 mt-0.5">${esc(message)}</p>
      <div class="mt-2 flex flex-wrap gap-2">
        <button type="button" class="btn-outline" data-action="${retryAction}">${icon("retry", "w-4 h-4")} Try again</button>
        <button type="button" class="btn-outline" data-action="sample" data-id="s1">Try a sample</button>
      </div>
    </div>`;
}

function clearChitAlert() {
  const slot = $("#chit-alert");
  if (slot) slot.innerHTML = "";
}

// ------------------------------------------------------------------ matches

/** Big score number + a chunky bar that fills to the score (see fillRings). */
function scoreBar(score) {
  const share = Math.max(0, Math.min(100, Number(score) || 0)) / 100;
  return `
    <div class="flex-none w-20 text-right" role="img" aria-label="Match score ${score} out of 100">
      <p class="font-num text-[2rem] leading-none" aria-hidden="true">${score}</p>
      <div class="score mt-1" aria-hidden="true"><i class="score-fill" data-to="${share.toFixed(2)}"></i></div>
    </div>`;
}

function reasonHTML(reason) {
  const mark = reason.charAt(0);
  const text = reason.slice(1).trim();
  const style = { "✓": "text-ink", "~": "text-slate-500", "✗": "text-chilli", "?": "text-slate-500" }[mark] || "text-slate-500";
  return `<li class="flex gap-1.5"><span class="${style} font-bold w-3 flex-none" aria-hidden="true">${esc(mark)}</span><span>${esc(text)}</span></li>`;
}

/** First name without "(sample)": "Priya (sample)" -> "Priya". */
function firstName(name) {
  return String(display("name", name) || "").split(/\s+/)[0] || "";
}

function matchRow(r, m, i) {
  const best = i === 0;
  const isListing = r.kind === "listing";
  const name = isListing ? m.name : m.title;
  const label = isListing ? display("name", m.name) : m.title;
  const avatar = isListing ? initials(m.name) : esc(String(m.listing_id || "").replace(/^L0*/, "") || "?");
  const sample = isListing && /\(sample\)/i.test(m.name) ? '<span class="text-xs font-normal text-slate-500"> (sample)</span>' : "";
  const client = isListing ? firstName(m.name) : (r.requirement && r.requirement.name ? firstName(r.requirement.name) : "");
  const send = isListing
    ? `Send to ${client || "client"} on WhatsApp`
    : (client ? `Send this flat to ${client} on WhatsApp` : "Send this flat on WhatsApp");
  return `
    <li class="match ${best ? "best" : ""}" style="--d:${120 + i * 80}ms">
      ${best ? '<span class="ribbon">Best fit</span>' : ""}
      <div class="flex items-center gap-3">
        <span class="avatar w-11 h-11 rounded-full flex items-center justify-center text-xs font-bold flex-none" style="background:${colourFor(name)}" aria-hidden="true">${avatar}</span>
        <div class="min-w-0 flex-1">
          <p class="font-semibold leading-tight truncate">${esc(label)}${sample}</p>
          ${isListing ? "" : `<p class="id-tag">${esc(m.listing_id)}</p>`}
        </div>
        ${scoreBar(m.score)}
      </div>
      <ul class="mt-2.5 space-y-1 text-sm text-slate-700">${(m.reasons || []).map(reasonHTML).join("")}</ul>
      <a href="${esc(m.whatsapp_url)}" target="_blank" rel="noopener" class="${best ? "btn-solid" : "btn-outline"} w-full mt-3" data-toast="Opening WhatsApp" data-sent>
        ${icon("chat", "w-5 h-5")} ${esc(send)}
      </a>
    </li>`;
}

function shareHTML(r) {
  const s = r.share || {};
  const isListing = r.kind === "listing";
  return `
    <section id="sec-send" class="story-sec" aria-label="Send">
      ${secLabel(4, "Send", "Phone numbers are never shared")}
      <div class="send-grid">
        <a href="${esc(s.whatsapp_url)}" target="_blank" rel="noopener" class="btn-ink" data-toast="Opening WhatsApp" data-sent>${icon("chat", "w-4 h-4")} Share ${isListing ? "listing" : "requirement"} on WhatsApp</a>
        <a href="${esc(s.group_whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline" data-toast="Opening WhatsApp" data-sent>${icon("group", "w-4 h-4")} Post to broker group</a>
        ${isListing && r.id ? `<button type="button" class="btn-outline" data-action="share-card" data-id="${esc(r.id)}" data-sent>${icon("image", "w-4 h-4")} <span>Make a share card</span></button>` : ""}
        <button type="button" class="btn-outline" data-action="copy" data-sent>${icon("copy", "w-4 h-4")} Copy text</button>
      </div>
      <details class="preview">
        <summary>See the messages first</summary>
        <pre>${esc(s.text)}</pre>
        <pre>${esc(s.group_text)}</pre>
      </details>
    </section>`;
}

function matchesHTML(r) {
  const isListing = r.kind === "listing";
  const rows = (r.matches || []).map((m, i) => matchRow(r, m, i)).join("");
  const empty = `<div class="py-5 text-center">${SLIP_DRAWING}
      <p class="mt-2 text-sm text-slate-600">${isListing ? "No saved client fits yet (score 50+). Post it to your broker group below." : "No listing fits yet (score 50+)."}</p></div>`;
  const count = (r.matches || []).length;
  return `
    <div class="story-tail">
      <section id="sec-clients" class="story-sec" aria-label="Clients who fit">
        ${secLabel(3, isListing ? "Clients who fit" : "Flats that fit", count ? `Top ${count} of your saved clients` : "")}
        ${rows ? `<ul class="matches">${rows}</ul>` : empty}
      </section>
      ${shareHTML(r)}
    </div>`;
}

// ------------------------------------------------------------------ ask your inventory (client requirement -> listings)

/** The saved client-requirement sample (s5). */
function askSampleId() {
  const hit = state.samples.find((s) => s.kind === "requirement");
  return hit ? hit.id : "s5";
}

function askEmpty() {
  return `
    <div class="guide">
      <p class="eyebrow">No client yet</p>
      <p class="guide-say">Say what the client needs, like: <q>Client Priya, 2BHK in Kondapur or Gachibowli, budget 30 thousand, car parking</q></p>
      <p class="mt-3 text-sm text-slate-600">Cheeti scores every flat in your inventory and shows the best three, with the reasons.</p>
      <button type="button" class="btn-solid mt-5" data-action="sample" data-id="${esc(askSampleId())}">${icon("speaker", "w-4 h-4")} Play a sample client</button>
    </div>`;
}

function askSkeleton() {
  const row = `
    <div class="rounded-2xl border-2 border-ink/20 bg-paper p-3">
      <div class="flex gap-3 items-center"><div class="sk w-11 h-11 rounded-full"></div>
        <div class="flex-1"><div class="sk h-4 w-2/3"></div><div class="sk h-3 w-1/2 mt-2"></div></div>
        <div class="sk w-14 h-8"></div></div>
      <div class="sk h-11 w-full mt-3"></div>
    </div>`;
  return `
    <div class="guide space-y-3" aria-busy="true" aria-label="Searching your listings">
      <span class="sk h-7 w-3/4"></span><span class="sk h-4 w-1/2"></span>${row}${row}
    </div>`;
}

function askError(message) {
  return `
    <div class="guide" role="alert">
      <p class="eyebrow">That search didn't go through</p>
      <p class="guide-say">${esc(message)}</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <button type="button" class="btn-solid" data-action="ask-retry">${icon("retry", "w-4 h-4")} Retry</button>
        <button type="button" class="btn-outline" data-action="sample" data-id="${esc(askSampleId())}">Try a sample</button>
      </div>
    </div>`;
}

/** What the client asked for: neutral pills for heard fields, questions for missing ones. */
function askNeedsHTML(r) {
  const fields = r.fields || [];
  const pills = fields
    .filter((f) => f.status === "green" && !["deal", "name", "bhk", "localities", "budget"].includes(f.name))
    .map((f) => `<span class="inline-flex items-center gap-1 rounded-full border border-slate-300 bg-bone px-2.5 py-1 text-xs font-semibold">${icon(FIELD_ICON[f.name] || "note", "w-3.5 h-3.5")}${esc(display(f.name, f.value))}</span>`)
    .join("");
  const asks = fields.filter((f) => f.status === "yellow" || f.status === "red").map((f) => {
    const q = splitQuestion(f.question);
    return `<div class="chip st-${f.status} col-span-2"><p class="text-sm font-semibold">${esc(q.te || q.en)}</p>${q.te ? `<p class="text-xs text-slate-600">${esc(q.en)}</p>` : ""}</div>`;
  }).join("");
  return `${pills ? `<div class="mt-3 flex flex-wrap gap-1.5">${pills}</div>` : ""}
    ${asks ? `<div class="mt-3 grid gap-2">${asks}</div>` : ""}`;
}

function askHTML(r) {
  const h = headline(r);
  const matches = r.matches || [];
  const rows = matches.map((m, i) => matchRow(r, m, i)).join("");
  const s = r.share || {};
  const count = matches.length ? `${matches.length} flat${matches.length === 1 ? "" : "s"} fit` : "No flat fits yet";
  const none = `
    <div class="mt-3 rounded-2xl border border-dashed border-slate-300 p-4 text-center">
      <p class="text-sm font-medium">No listing scores 50+ for this client yet.</p>
      <p class="text-xs text-slate-600 mt-0.5">Post the requirement to your broker group instead.</p>
    </div>`;
  return `
    <article class="story-card solo-card" style="border-radius:var(--radius)" aria-label="Matches for ${esc(h.title)}">
      <div class="story-top">
        <span class="pill">${esc(h.pill)}</span>
        <button type="button" class="icon-btn" data-action="ask-close" aria-label="Close this search">${icon("close", "w-5 h-5")}</button>
      </div>
      <section class="story-sec">
        ${secLabel(1, "What the client needs")}
        <div class="mt-3 flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
          <h3 class="big-title min-w-0">${esc(h.title)}</h3>
          <p class="big-amount flex-none">${esc(h.big)} <span class="font-sans text-sm font-medium text-slate-500 tracking-normal">${esc(h.small)}</span></p>
        </div>
        ${askNeedsHTML(r)}
        ${transcriptHTML(r)}
        ${timingHTML(r.timings_ms || {})}
      </section>
      <section class="story-sec">
        ${secLabel(2, "Flats that fit", esc(count))}
        <p class="readback">“${esc(r.readback ? mainReadback(r) : "")}”</p>
        <div class="actions !mt-3">
          <button type="button" class="btn-outline" data-action="ask-hear" aria-label="Hear the summary of matches">${icon("speaker", "w-4 h-4")} <span>Hear it</span></button>
        </div>
        ${rows ? `<ul class="matches mt-5">${rows}</ul>` : none}
      </section>
      <section class="story-sec">
        ${secLabel(3, "Send")}
        <div class="send-grid">
          ${s.group_whatsapp_url ? `<a href="${esc(s.group_whatsapp_url)}" target="_blank" rel="noopener" class="btn-ink" data-toast="Opening WhatsApp">${icon("group", "w-4 h-4")} Post requirement to broker group</a>` : ""}
          ${s.text ? `<button type="button" class="btn-outline" data-action="ask-copy">${icon("copy", "w-4 h-4")} Copy requirement</button>` : ""}
        </div>
      </section>
    </article>`;
}

/** Open the "Find for a client" tab and bring its results into view. */
function scrollToAsk() {
  showTab("ask");
  const card = $("#ask-results");
  const top = card.getBoundingClientRect().top;
  if (top < 0 || top > window.innerHeight * 0.6) {
    card.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
  }
}

function acceptAsk(res) {
  const slot = $("#ask-results");
  if (!res.ok) { state.autoplay = false; slot.innerHTML = askError(res.error); return false; }
  state.ask = res.data;
  slot.innerHTML = askHTML(res.data);
  fillRings();
  playPending();
  rendered(slot, { fresh: true });
  return true;
}

/** Run one requirement request into the Ask card: skeleton -> matches, or an error with Retry. */
function askRequest(request, retry) {
  state.askRetry = retry;
  return guarded(async () => {
    const epoch = state.askEpoch;
    $("#ask-results").innerHTML = askSkeleton();
    scrollToAsk();
    const res = await request();
    if (epoch === state.askEpoch) acceptAsk(res);
  });
}

function clearAsk() {
  if (recording && recording.target === "ask") finishRecording(recording, null, { silent: true });
  if (session && session.target === "ask") endSession(session, { silent: true });
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  stopPlayer();
  state.askEpoch += 1;
  state.ask = null;
  state.askRetry = null;
  $("#ask-input").value = "";
  $("#ask-results").innerHTML = askEmpty();
}

// ------------------------------------------------------------------ sample recordings

/** Pause every <audio> on the page except one (so recordings and read-backs never overlap). */
function pauseAudio(except = null) {
  document.querySelectorAll("audio").forEach((a) => { if (a !== except) { try { a.pause(); } catch (_) { /* gone */ } } });
}

/** A sample was tapped: play its recording once the card is drawn (if the browser allows). */
function playPending() {
  if (!state.autoplay) return;
  state.autoplay = false;
  const el = document.querySelector("audio[data-autoplay]");
  if (!el) return;
  el.removeAttribute("data-autoplay");
  pauseAudio(el);
  stopPlayer();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  el.preload = "auto";
  const played = el.play();
  if (played && played.catch) played.catch((err) => console.info("[cheeti] sample audio needs a tap:", err && err.name));
}

// ------------------------------------------------------------------ render a RESULT

function changedFields(prev, next) {
  const out = {};
  if (!prev || !next) return out;
  for (const key of LISTING_KEYS) {
    if (JSON.stringify(prev[key] ?? null) !== JSON.stringify(next[key] ?? null)) out[key] = display(key, prev[key]);
  }
  return out;
}

function learnLocalities(r) {
  for (const f of r.fields || []) {
    if (f.options && f.options.length) state.localities = f.options;
  }
  let list = $("#loc-list");
  if (!list && state.localities.length) {
    list = document.createElement("datalist");
    list.id = "loc-list";
    document.body.appendChild(list);
  }
  if (list) list.innerHTML = state.localities.map((n) => `<option value="${esc(n)}"></option>`).join("");
}

function renderResult(r, opts = {}) {
  learnLocalities(r);
  const paint = () => {
    if (!opts.keepChit) $("#result-card").innerHTML = chitHTML(r, opts);
    if (!opts.chitOnly) { $("#matches-card").innerHTML = matchesHTML(r); showTail(true); }
    updateSteps();
    const focusMe = $("[data-autofocus]");
    if (focusMe) {
      const input = focusMe.parentElement.querySelector("input, select");
      if (input) input.focus();
    }
    if (opts.changed) {
      setTimeout(() => document.querySelectorAll(".old").forEach((el) => { el.style.opacity = "0"; }), 1500);
      setTimeout(() => document.querySelectorAll(".old").forEach((el) => el.remove()), 1800);
    }
    fillRings();
    playPending();
    rendered($("#story"), { fresh: Boolean(opts.fresh), changed: opts.changed || null });
  };
  paint();
}

/** Tell fx.js (motion, optional) that new content is on screen. */
function rendered(root, detail = {}) {
  if (!root) return;
  document.dispatchEvent(new CustomEvent("cheeti:render", { detail: { root, ...detail } }));
}

// ------------------------------------------------------------------ motion helpers

function reducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function finePointer() {
  return window.matchMedia("(hover: hover) and (pointer: fine)").matches;
}

/** Score bars (and any older rings) start empty and fill to their score. */
function fillRings() {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    document.querySelectorAll(".score-fill[data-to]").forEach((bar, i) => {
      bar.style.transitionDelay = `${180 + i * 110}ms`;
      bar.style.transform = `scaleX(${bar.dataset.to})`;
      bar.removeAttribute("data-to");
    });
    document.querySelectorAll(".ring-fill[data-to]").forEach((ring, i) => {
      ring.style.transitionDelay = `${120 + i * 90}ms`;
      ring.style.strokeDashoffset = ring.dataset.to;
      ring.removeAttribute("data-to");
    });
  }));
}

/** Phone: the dark mic bar shows on the New listing tab once the hero is scrolled past. */
function syncBottomBar() {
  const bar = $("#bottom-bar");
  if (!bar) return;
  const busy = Boolean((session && session.target === "main") || (recording && recording.target === "main"));
  const mainMicOnScreen = state.micVisible && state.tab === "new";
  bar.classList.toggle("away", !busy && (state.heroVisible || state.tab !== "new" || mainMicOnScreen));
}

function initBottomBar() {
  const hero = $("#top");
  if (!hero || !("IntersectionObserver" in window)) { state.heroVisible = false; syncBottomBar(); return; }
  new IntersectionObserver(([entry]) => {
    state.heroVisible = entry.isIntersecting;
    syncBottomBar();
  }, { threshold: 0.25 }).observe(hero);
  // No second mic while the big one is already on screen.
  new IntersectionObserver(([entry]) => {
    state.micVisible = entry.isIntersecting;
    syncBottomBar();
  }, { threshold: 0.4 }).observe($("#mic-wrap"));
}

/** Smooth scroll unless reduced motion; fx.js (Lenis) takes over when it is running. */
function scrollToEl(el, block = "start") {
  if (!el) return;
  if (window.cheetiFx && window.cheetiFx.scrollTo(el, block)) return;
  el.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block });
}

/** Hero mic: open New listing, scroll to the mic and start listening (same tap, so the browser allows the mic). */
function heroMic() {
  showTab("new");
  scrollToEl(window.matchMedia("(min-width: 1024px)").matches ? $("#app") : $("#input-card"));
  listen("main");
}

/** Hero "Play a sample": open New listing and run the first sample. */
function heroSample() {
  showTab("new");
  scrollToEl($("#app"));
  const first = state.samples.find((s) => s.kind !== "requirement") || state.samples[0];
  runSample(first ? first.id : "s1");
}

// ------------------------------------------------------------------ several voice notes

function batchItemHTML(item, i) {
  if (item.error) {
    return `
      <li class="rounded-xl border border-slate-200 bg-paper p-3" role="alert">
        <p class="text-xs text-slate-500 truncate">${esc(item.filename || `Voice note ${i + 1}`)}</p>
        <p class="text-sm font-semibold mt-0.5">That note didn't work</p>
        <p class="text-xs text-slate-600 mt-0.5">${esc(item.error)}</p>
        <button type="button" class="btn-outline mt-2" data-action="sample" data-id="s1">Try a sample</button>
      </li>`;
  }
  const h = headline(item);
  const checks = (item.fields || []).filter((f) => f.status === "yellow" || f.status === "red").length;
  const active = i === state.batchIndex;
  return `
    <li>
      <button type="button" data-action="open-note" data-index="${i}" aria-pressed="${active}"
              class="w-full min-h-[44px] text-left rounded-xl border ${active ? "border-brand ring-2 ring-brand/20" : "border-slate-200"} bg-white p-3 hover:border-brand">
        <span class="block text-xs text-slate-500 truncate">${esc(item.id || "")}${item.filename ? ` · ${esc(item.filename)}` : ""}</span>
        <span class="block font-semibold truncate">${esc(h.title)}</span>
        <span class="block text-sm text-slate-600">${esc(h.big)}${esc(h.small)}${checks ? ` · <span class="font-bold text-ink">${checks} to check</span>` : ""}</span>
      </button>
    </li>`;
}

function renderBatch() {
  const strip = $("#notes-strip");
  if (!strip) return;
  if (!state.batch) { strip.hidden = true; strip.innerHTML = ""; return; }
  const ok = state.batch.filter((x) => !x.error).length;
  strip.hidden = false;
  strip.innerHTML = `
    <div class="card p-3 mb-4">
      <p class="px-1 eyebrow">${state.batch.length} voice notes · ${ok} listing${ok === 1 ? "" : "s"} · tap one to open it</p>
      <ul class="mt-2 grid gap-2 sm:grid-cols-2">${state.batch.map(batchItemHTML).join("")}</ul>
    </div>`;
}

function clearBatch() {
  state.batch = null;
  state.batchIndex = 0;
  renderBatch();
}

/** One voice note -> its chit. Several -> a strip of cards, the first good one opened. */
function showNotes(list) {
  if (list.length === 1) {
    if (list[0].error) { showError(list[0].error); return; }
    accept({ ok: true, data: list[0] });
    return;
  }
  const first = list.findIndex((x) => !x.error);
  if (first < 0) { showError(list[0].error); return; }
  state.batch = list;
  state.batchIndex = first;
  accept({ ok: true, data: list[first] }, { keepBatch: true });
  const ok = list.filter((x) => !x.error).length;
  toast(`${ok} of ${list.length} voice notes saved to My inventory`, { tab: "inventory", label: "Open →" });
}

function openNote(index) {
  const item = state.batch && state.batch[index];
  if (!item || item.error) return;
  state.batchIndex = index;
  accept({ ok: true, data: item }, { keepBatch: true });
}

/** Keep the batch card in step after a fix to the open chit. */
function syncBatch(result) {
  if (!state.batch || !result) return;
  const i = state.batch.findIndex((x) => !x.error && x.id && x.id === result.id && x.kind === result.kind);
  if (i >= 0) {
    state.batch[i] = { ...result, filename: state.batch[i].filename, audio_url: state.batch[i].audio_url };
  }
  renderBatch();
}

/** Show a new or updated RESULT. */
function accept(response, { fresh = true, prev = null, savedToast = null, keepBatch = false, announce = true } = {}) {
  if (!response.ok) {
    state.autoplay = false;
    showError(response.error);
    return false;
  }
  if (response.data && response.data.kind === "requirement") {
    // Safety net: client requirements always belong in the Ask card, never the listing.
    restoreMain();
    showTab("ask");
    return acceptAsk(response);
  }
  state.editing = null;
  if (fresh) state.sent = false;
  if (fresh && !keepBatch) clearBatch();
  const ownRecording = state.result && String(state.result.audio_url || "").startsWith("blob:");
  if (!fresh && ownRecording && response.data && !response.data.audio_url) {
    response.data.audio_url = state.result.audio_url;   // keep the broker's own recording playable
  }
  state.result = response.data;
  syncBatch(state.result);
  syncInbox(state.result);
  const changed = prev ? changedFields(prev, response.data.listing) : null;
  showTab("new");
  renderResult(response.data, { fresh, changed });
  if (window.matchMedia("(max-width: 1023px)").matches && fresh) scrollToEl($("#result-card"));
  if (savedToast) {
    const none = prev && changed && !Object.keys(changed).length;
    toast(none ? "Nothing changed — try e.g. “rent 27 thousand”" : savedToast);
  } else if (fresh && announce && !keepBatch && response.data.id) {
    toast("Listing saved", { tab: "inventory", label: "Saved to My inventory →" });
    const h = headline(response.data);
    document.dispatchEvent(new CustomEvent("cheeti:saved", { detail: { id: response.data.id, title: h.title, amount: h.big + (h.small || "") } }));
  }
  loadLists();
  return true;
}

// ------------------------------------------------------------------ actions

async function guarded(fn) {
  if (state.busy) { toast("Still working on the last one…"); return; }
  state.busy = true;
  try { await fn(); } finally { state.busy = false; }
}

/** True if results were closed while this request was in flight. */
function stale(epoch) {
  return epoch !== state.epoch;
}

/** Put the chit and matches back as they were (after a skeleton that turned out not to be needed). */
function restoreMain() {
  if (state.result) {
    renderResult(state.result);
  } else {
    $("#result-card").innerHTML = emptyChit();
    $("#matches-card").innerHTML = "";
    showTail(false);
    updateSteps();
  }
}

/** Sample button: run its saved transcript; its recording plays (if the file exists). */
function runSample(id) {
  const sample = state.samples.find((s) => s.id === id);
  const path = `/api/samples/${encodeURIComponent(id)}/run`;
  if (sample && sample.kind === "requirement") {
    return askRequest(async () => {
      const res = await api(path, { method: "POST" });
      state.autoplay = res.ok;
      if (res.ok) $("#ask-input").value = res.data.transcript_en || "";
      return res;
    }, () => runSample(id));
  }
  state.lastAction = () => runSample(id);
  return guarded(async () => {
    const epoch = state.epoch;
    state.via = "voice note";
    showTab("new");
    showLoading();
    const res = await api(path, { method: "POST" });
    if (stale(epoch)) return;
    state.autoplay = res.ok;
    accept(res);
  });
}

function runText(text, kind, via = "typed note") {
  if (kind === "update") return runCommand(text);
  if (kind === "requirement") {
    return askRequest(() => api("/api/text", { method: "POST", body: { text, kind } }),
      () => runText(text, kind, via));
  }
  state.lastAction = () => runText(text, kind, via);
  return guarded(async () => {
    const epoch = state.epoch;
    state.via = via;
    showLoading();
    const res = await api("/api/text", { method: "POST", body: { text, kind } });
    if (!stale(epoch)) accept(res);
  });
}

function amend(text, retryAction = "say-fix") {
  const r = state.result;
  if (!r || r.kind !== "listing") return toast("Make a listing first");
  return guarded(async () => {
    const epoch = state.epoch;
    clearChitAlert();
    const res = await api(`/api/listings/${encodeURIComponent(r.id)}/amend`, { method: "POST", body: { text } });
    if (stale(epoch)) return;
    if (!res.ok) { showChitAlert(res.error, retryAction); return; }
    accept(res, { fresh: false, prev: r.listing, savedToast: "Updated" });
  });
}

/** The read-back in the broker's language: Hindi-English for a hi-en note, else Telugu-English. */
function mainReadback(r) {
  return r.language === "hi-en" && r.readback.hi ? r.readback.hi : r.readback.te;
}

/** Red area chip: "New area? Add 'Shanti Nagar'" -> save it for this broker, then use it. */
async function addArea(name) {
  const r = state.result;
  if (!r || r.kind !== "listing" || !name) return;
  const res = await api("/api/areas", { method: "POST", body: { name, near: [] } });
  if (!res.ok) { toast(res.error); return; }
  toast(`Added ${res.data.area.name} — Cheeti knows it from now on`);
  await fix("locality", res.data.area.name);
}

function fix(field, value) {
  const r = state.result;
  if (!r || r.kind !== "listing") return;
  return guarded(async () => {
    const epoch = state.epoch;
    const res = await api(`/api/listings/${encodeURIComponent(r.id)}/fix`, { method: "POST", body: { field, value } });
    if (stale(epoch)) return;
    if (!res.ok) return toast(res.error);
    accept(res, { fresh: false, prev: r.listing, savedToast: "Saved" });
  });
}

/** Close the chit and matches and go back to the empty state. Saved listings stay saved. */
function clearResults({ scroll = true } = {}) {
  if (session) endSession(session, { silent: true });
  if (recording) finishRecording(recording, null, { silent: true });
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  stopPlayer();
  clearBatch();
  state.epoch += 1;
  state.result = null;
  state.editing = null;
  state.lastAction = null;
  state.sent = false;
  $("#result-card").innerHTML = emptyChit();
  $("#matches-card").innerHTML = "";
  showTail(false);
  updateSteps();
  $("#text-input").value = "";
  if (scroll && window.matchMedia("(max-width: 1023px)").matches) scrollToEl($("#input-card"));
}

// ------------------------------------------------------------------ hear it (Sarvam, then device voice)

const ttsUrls = new Map();   // "te|text" -> object URL of the WAV
let player = null;

function stopPlayer() {
  if (player) { try { player.pause(); } catch (_) { /* gone */ } }
  player = null;
}

/** WAV object URL for the text from /api/tts, or null (reason logged). */
async function ttsUrl(text, language) {
  const key = `${language}|${text}`;
  if (ttsUrls.has(key)) return ttsUrls.get(key);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  try {
    const res = await fetch("/api/tts", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, language }), signal: controller.signal,
    });
    const type = res.headers.get("content-type") || "";
    if (!res.ok || !type.startsWith("audio/")) {
      let reason = null;
      try { reason = (await res.json()).error; } catch (_) { reason = res.status; }
      console.warn("[cheeti voice] read-back failed:", language, reason);
      return null;
    }
    const url = URL.createObjectURL(await res.blob());
    ttsUrls.set(key, url);
    return url;
  } catch (err) {
    console.warn("[cheeti voice] read-back failed:", language, err);
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** Play a URL. true = playing, "blocked" = browser wants another tap, false = failed. */
async function playUrl(url) {
  const audioEl = new Audio(url);
  player = audioEl;
  audioEl.onended = () => { if (player === audioEl) player = null; };
  try {
    await audioEl.play();
    return true;
  } catch (err) {
    console.warn("[cheeti voice] could not play read-back:", err);
    if (player === audioEl) player = null;
    return err && err.name === "NotAllowedError" ? "blocked" : false;
  }
}

/** True while this RESULT is still on screen (the chit or the Ask card). */
function shown(r) {
  return r === state.result || r === state.ask;
}

/** Hear it: Sarvam Telugu read-back, else Sarvam English, else the device voice.
 *  `r` is the chit's RESULT or the Ask card's; `action` names its button. */
async function hear(r = state.result, action = "hear") {
  if (!r || !r.readback) return;
  pauseAudio();
  if (!live()) { deviceVoice(r); return; }
  if (player) { stopPlayer(); return; }
  if ("speechSynthesis" in window && window.speechSynthesis.speaking) { window.speechSynthesis.cancel(); return; }
  if (state.hearing) return;
  state.hearing = true;
  const button = $(`[data-action="${action}"] span`);
  if (button) button.textContent = "Loading…";
  try {
    const first = r.language === "hi-en" && r.readback.hi ? [r.readback.hi, "hi"] : [r.readback.te, "te"];
    const tries = [first, [r.readback.en, "en"]].filter(([text]) => text && text.trim());
    for (const [text, language] of tries) {
      const url = await ttsUrl(text, language);
      if (!url || !shown(r)) continue;
      const played = await playUrl(url);
      if (played === true) return;
      if (played === "blocked") { toast("Tap Hear it again to play"); return; }
    }
    if (!shown(r)) return;
    toast("Sarvam voice isn't available — using the device voice");
    deviceVoice(r);
  } finally {
    state.hearing = false;
    const label = $(`[data-action="${action}"] span`);
    if (label) label.textContent = "Hear it";
  }
}

/** The device's own voice (speechSynthesis) — demo mode and the last fallback. */
function deviceVoice(r = state.result) {
  if (!r || !r.readback) return;
  deviceSay(r.readback.en || r.readback.te);
}

/** Speak any text with the device voice (tapping again stops it). */
function deviceSay(text) {
  if (!text) return;
  if (!("speechSynthesis" in window)) return toast("Voice playback isn't available in this browser");
  const synth = window.speechSynthesis;
  if (synth.speaking) { synth.cancel(); return; }
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = "en-IN";
  const voice = synth.getVoices().find((v) => v.lang === "en-IN") || synth.getVoices().find((v) => /^en/.test(v.lang));
  if (voice) utter.voice = voice;
  utter.rate = 0.98;
  synth.speak(utter);
}

// ------------------------------------------------------------------ browser speech recognition

// The mic is opened ONLY by SpeechRecognition. Opening it a second time (getUserMedia for a
// waveform) can make Chrome end recognition the moment it starts, so the waveform is driven
// by the recognition's own speech events instead.

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let session = null;   // one listening session: see listen()
const wave = { settle: 0 };
let clock = { timer: 0, start: 0 };

function vlog(...args) {
  console.info("[cheeti voice]", ...args);
}

/** Start listening for a target ("main" | "ask" | "fix"); tapping again stops.
 *  Live mode records audio for Sarvam; demo mode uses browser speech recognition. */
function listen(target) {
  if (recording) { vlog("stop tapped (recording)"); stopRecording(recording); return; }
  if (live() && canRecord() && !session) { record(target); return; }
  if (!Recognition) { voiceFailed(target, live() ? LIVE_ERRORS.unsupported : NO_VOICE); return; }
  if (session) { vlog("stop tapped"); stopListening(session); return; }
  if (target === "fix") clearChitAlert();
  pauseAudio();
  const s = {
    recognition: null, target, final: "", interim: "", error: null, done: false,
    heard: false, restarts: 0, stopping: false, timer: 0, grace: 0, silence: 0,
  };
  session = s;
  setListening(target, true);
  if (!startRecognition(s)) return;
  s.timer = setTimeout(() => { vlog("20 s limit reached"); stopListening(s); }, MAX_LISTEN_MS);
}

function newRecognition(s) {
  const r = new Recognition();
  r.lang = "en-IN";
  r.continuous = true;
  r.interimResults = true;
  r.maxAlternatives = 1;
  r.onstart = () => vlog("listening", s.target);
  r.onspeechstart = () => bumpWave(s);
  r.onresult = (event) => onSpeechResult(s, event);
  r.onerror = (event) => {
    console.warn("[cheeti voice] error:", event.error, event.message || "");
    s.error = event.error;
    if (FATAL_VOICE_ERRORS.includes(event.error)) endSession(s);
  };
  r.onend = () => onRecognitionEnd(s);
  return r;
}

/** Create and start a recognition for this session; false if the browser refused. */
function startRecognition(s) {
  try {
    s.recognition = newRecognition(s);
    s.recognition.start();
    return true;
  } catch (err) {
    console.warn("[cheeti voice] could not start:", err);
    s.error = "start";
    endSession(s);
    return false;
  }
}

function onSpeechResult(s, event) {
  if (s.done) return;
  let fin = "";
  let inter = "";
  for (let i = 0; i < event.results.length; i += 1) {
    const t = event.results[i][0].transcript;
    if (event.results[i].isFinal) fin += `${t} `; else inter += t;
  }
  s.final = fin;
  s.interim = inter;
  const text = `${fin}${inter}`.trim();
  if (!text) return;
  s.heard = true;
  showInterim(s.target, text);
  bumpWave(s);
  // Stop after 2 s with no new words (only once something was said).
  clearTimeout(s.silence);
  s.silence = setTimeout(() => { vlog("2 s of silence"); stopListening(s); }, SILENCE_MS);
}

/** Recognition ended. Before any words (and not stopped by us): restart once. */
function onRecognitionEnd(s) {
  vlog("ended", s.error ? `(${s.error})` : "");
  if (s.done) return;
  const canRestart = !s.stopping && !s.heard && s.restarts < MAX_RESTARTS
    && !FATAL_VOICE_ERRORS.includes(s.error);
  if (canRestart) {
    s.restarts += 1;
    s.error = null;
    vlog("ended before any words — restarting once");
    startRecognition(s);
    return;
  }
  endSession(s);
}

/** Ask recognition to stop; if it never reports back, reset anyway. */
function stopListening(s) {
  if (s.done) return;
  s.stopping = true;
  clearTimeout(s.silence);
  try { s.recognition.stop(); } catch (err) { console.warn(err); }
  clearTimeout(s.grace);
  s.grace = setTimeout(() => endSession(s), STOP_GRACE_MS);
}

/** The ONE way recording ends: always resets the mic + timer, then sends or explains. */
function endSession(s, { silent = false } = {}) {
  if (s.done) return;
  s.done = true;
  clearTimeout(s.timer);
  clearTimeout(s.grace);
  clearTimeout(s.silence);
  if (session === s) session = null;
  const r = s.recognition;
  if (r) {
    r.onstart = null;
    r.onspeechstart = null;
    r.onresult = null;
    r.onerror = null;
    r.onend = null;
    try { r.abort(); } catch (_) { /* already stopped */ }
  }
  setListening(s.target, false);
  if (silent) return;
  const text = `${s.final} ${s.interim}`.replace(/\s+/g, " ").trim();
  if (!text) {
    voiceFailed(s.target, VOICE_ERRORS[s.error] || VOICE_ERRORS.empty);
    return;
  }
  if (s.target === "main") runText(text, "listing", "voice note");
  else if (s.target === "ask") runText(text, "requirement", "voice note");
  else if (s.target === "update") { $("#update-input").value = text; runCommand(text); }
  else if (s.target === "fix") amend(text, "say-fix");
}

/** Friendly error card with Retry + "Try a sample" (inside the chit for Say a fix). */
function voiceFailed(target, message) {
  if (target === "fix" && state.result) {
    showChitAlert(message, "say-fix");
    return;
  }
  if (target === "update") {
    showUpdateError(message, () => listen("update"));
    return;
  }
  if (target === "ask") {
    state.askRetry = () => listen(target);
    $("#ask-results").innerHTML = askError(message);
    scrollToAsk();
    return;
  }
  state.lastAction = () => listen(target);
  showError(message);
}

/** Show the words live while the broker talks. */
function showInterim(target, text) {
  if (target === "main") {
    $("#mic-live").textContent = text;
    $("#bar-sub").textContent = text || "Listening…";
  }
  if (target === "ask") $("#ask-input").value = text;
  if (target === "update") $("#update-input").value = text;
  if (target === "fix") { const box = $("#fix-text"); if (box) box.value = text; }
}

const SMALL_MICS = { ask: "#ask-mic", update: "#update-mic", fix: "#say-fix" };

function setListening(target, on) {
  if (target === "main") {
    $("#mic-wrap").classList.toggle("recording", on);
    $("#rec-meta").hidden = !on;
    ["#mic", "#bar-mic"].forEach((sel) => {
      const b = $(sel);
      b.setAttribute("aria-pressed", String(on));
      b.setAttribute("aria-label", on ? "Stop and send" : MIC_TEXT.aria);
    });
    document.dispatchEvent(new CustomEvent("cheeti:listening", { detail: { on } }));
    $("#mic-icon").innerHTML = on ? SVG.stop : SVG.mic;
    $("#bar-mic-icon").innerHTML = on ? SVG.stop : SVG.mic;
    if (on) {
      $("#mic-live").textContent = "Listening…";
      $("#bar-sub").textContent = "Listening… tap to stop";
      startClock();
      startWave();
    } else {
      $("#mic-live").textContent = "";
      $("#bar-sub").textContent = "Tap the mic, speak, tap again";
      stopClock();
      stopWave();
    }
    syncBottomBar();
    updateSteps(on ? "listening" : undefined);
  } else {
    const btn = SMALL_MICS[target] ? $(SMALL_MICS[target]) : null;
    if (btn) {
      btn.classList.toggle("listening-small", on);
      btn.setAttribute("aria-pressed", String(on));
      const label = btn.querySelector("span");
      if (label && target === "fix") label.textContent = on ? "Listening… tap to stop" : "Say a fix";
    }
  }
}

function startClock() {
  clock.start = Date.now();
  const tick = () => {
    const secs = Math.floor((Date.now() - clock.start) / 1000);
    const text = `${String(Math.floor(secs / 60)).padStart(2, "0")}:${String(secs % 60).padStart(2, "0")}`;
    $("#mic-timer").textContent = text;
    $("#bar-title").textContent = `Listening · ${text}`;
  };
  tick();
  clock.timer = setInterval(tick, 500);
}

function stopClock() {
  clearInterval(clock.timer);
  $("#mic-timer").textContent = "00:00";
  $("#bar-title").textContent = MIC_TEXT.title;
}

function buildWave() {
  const box = $("#wave");
  if (box.children.length !== 32) box.innerHTML = "<span></span>".repeat(32);
  Array.from(box.children).forEach((bar, i) => { bar.style.animationDelay = `${(i % 8) * 90}ms`; bar.style.removeProperty("--lv"); });
  return box;
}

/** Waveform while listening: gentle idle bars, which jump whenever words arrive. */
function startWave() {
  buildWave().classList.add("idle");
}

function bumpWave(s) {
  if (!s || s.target !== "main" || s.done) return;
  const box = $("#wave");
  box.classList.remove("idle");
  Array.from(box.children).forEach((bar, i) => {
    const centre = 1 - Math.abs(i - 15.5) / 16;
    bar.style.setProperty("--lv", (0.2 + Math.random() * 0.8 * (0.35 + 0.65 * centre)).toFixed(3));
  });
  clearTimeout(wave.settle);
  wave.settle = setTimeout(() => {
    Array.from(box.children).forEach((bar) => { bar.style.removeProperty("--lv"); });
    if (session === s) box.classList.add("idle");
  }, 350);
}

function stopWave() {
  clearTimeout(wave.settle);
  const box = $("#wave");
  box.classList.remove("idle");
  Array.from(box.children).forEach((bar) => { bar.style.removeProperty("--lv"); });
}

// ------------------------------------------------------------------ live voice (MediaRecorder -> Sarvam)

// Tap to start, tap to stop. The recording goes to /api/notes (mic, Ask your inventory)
// or /api/stt (Say a fix). There are no live words: Sarvam hears the whole note at the end.

let recording = null;   // one live recording: see record()
const levels = { ctx: null, raf: 0 };

function live() {
  return Boolean(state.health && state.health.stt === "sarvam");
}

function canRecord() {
  return Boolean(window.MediaRecorder && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
}

function pickMimeType() {
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  const ok = window.MediaRecorder && typeof MediaRecorder.isTypeSupported === "function";
  return ok ? (types.find((t) => MediaRecorder.isTypeSupported(t)) || "") : "";
}

function extFor(type) {
  if (/ogg/.test(type)) return "ogg";
  if (/mp4|aac|m4a/.test(type)) return "m4a";
  if (/wav/.test(type)) return "wav";
  return "webm";
}

/** getUserMedia failure -> friendly message. */
function micError(err) {
  const name = err && err.name;
  if (name === "NotAllowedError" || name === "SecurityError") return VOICE_ERRORS["not-allowed"];
  if (name === "NotFoundError" || name === "OverconstrainedError") return VOICE_ERRORS["audio-capture"];
  if (name === "NotReadableError" || name === "AbortError") return LIVE_ERRORS.busy;
  return VOICE_ERRORS.start;
}

async function record(target) {
  if (target === "fix") clearChitAlert();
  stopPlayer();
  pauseAudio();
  const r = { target, stream: null, recorder: null, parts: [], started: 0, done: false, timer: 0, grace: 0 };
  recording = r;
  setListening(target, true);
  if (target === "main") { $("#mic-live").textContent = "Starting the mic…"; $("#bar-sub").textContent = "Starting the mic…"; }
  try {
    r.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    console.warn("[cheeti voice] mic error:", err && err.name, err);
    finishRecording(r, micError(err));
    return;
  }
  if (r.done) { stopTracks(r); return; }   // closed while the permission prompt was open
  try {
    const type = pickMimeType();
    r.recorder = type ? new MediaRecorder(r.stream, { mimeType: type }) : new MediaRecorder(r.stream);
    r.recorder.ondataavailable = (event) => { if (event.data && event.data.size) r.parts.push(event.data); };
    r.recorder.onstop = () => finishRecording(r);
    r.recorder.onerror = (event) => {
      console.warn("[cheeti voice] recorder error:", event.error || event);
      finishRecording(r, VOICE_ERRORS.start);
    };
    r.recorder.start(250);
  } catch (err) {
    console.warn("[cheeti voice] could not record:", err);
    finishRecording(r, VOICE_ERRORS.start);
    return;
  }
  r.started = Date.now();
  vlog("recording", target, r.recorder.mimeType || "(default type)");
  if (target === "main") { $("#mic-live").textContent = "Recording… tap to stop"; $("#bar-sub").textContent = "Recording… tap to stop"; }
  startLevels(r);
  r.timer = setTimeout(() => { vlog("60 s limit reached"); stopRecording(r); }, LIVE_MAX_MS);
}

/** Tap stop: let the recorder hand over the last bit, then finish (forced after 1.5 s). */
function stopRecording(r) {
  if (r.done) return;
  if (!r.recorder || r.recorder.state === "inactive") { finishRecording(r, null, { silent: !r.recorder }); return; }
  try { r.recorder.stop(); } catch (err) { console.warn(err); finishRecording(r); return; }
  clearTimeout(r.grace);
  r.grace = setTimeout(() => finishRecording(r), STOP_GRACE_MS);
}

function stopTracks(r) {
  if (r.stream) r.stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) { /* stopped */ } });
}

/** The ONE way a live recording ends: always resets mic + timer, then sends or explains. */
function finishRecording(r, errorMessage = null, { silent = false } = {}) {
  if (r.done) return;
  r.done = true;
  clearTimeout(r.timer);
  clearTimeout(r.grace);
  stopLevels();
  if (r.recorder) {
    r.recorder.ondataavailable = null;
    r.recorder.onstop = null;
    r.recorder.onerror = null;
    try { if (r.recorder.state !== "inactive") r.recorder.stop(); } catch (_) { /* stopped */ }
  }
  stopTracks(r);
  if (recording === r) recording = null;
  setListening(r.target, false);
  if (silent) return;
  if (errorMessage) { voiceFailed(r.target, errorMessage); return; }
  const type = (r.recorder && r.recorder.mimeType) || (r.parts[0] && r.parts[0].type) || "audio/webm";
  const blob = new Blob(r.parts, { type });
  const length = Date.now() - r.started;
  vlog("recorded", `${length} ms`, `${blob.size} bytes`);
  if (!r.started || length < MIN_NOTE_MS || blob.size < 800) {
    voiceFailed(r.target, VOICE_ERRORS.empty);
    return;
  }
  const name = `voice-note.${extFor(type)}`;
  if (r.target === "fix") { amendByVoice(blob, name); return; }
  if (r.target === "update") { commandByVoice(blob, name); return; }
  const note = { blob, name, audioUrl: URL.createObjectURL(blob) };
  sendNotes([note], r.target === "ask" ? "requirement" : "listing", r.target);
}

/** Voice notes -> /api/notes -> one RESULT each. Failures -> card with "Try a sample". */
function sendNotes(notes, kind, target = "main") {
  if (kind === "requirement") return sendRequirementNote(notes, target);
  state.lastAction = () => sendNotes(notes, kind, target);
  return guarded(async () => {
    const epoch = state.epoch;
    state.via = "voice note";
    stopPlayer();
    showLoading();
    if (target === "main") $("#mic-live").textContent = notes.length > 1 ? `Sending ${notes.length} voice notes…` : "Sarvam is listening…";
    const form = new FormData();
    notes.forEach((n) => form.append("files", n.blob, n.name));
    form.append("kind", kind);
    const res = await api("/api/notes", {
      method: "POST", form, timeout: VOICE_UPLOAD_MS + (notes.length - 1) * PER_NOTE_MS,
    });
    if (target === "main") $("#mic-live").textContent = "";
    if (stale(epoch)) return;
    if (!res.ok) { showError(res.error); return; }
    const list = (Array.isArray(res.data) ? res.data : [res.data]).map((item, i) => (
      item && !item.error && notes[i] ? { ...item, audio_url: notes[i].audioUrl, filename: notes[i].file ? notes[i].name : null }
        : { ...item, filename: (item && item.filename) || (notes[i] && notes[i].name) }));
    showNotes(list);
  });
}

/** A spoken (or uploaded) client requirement -> /api/notes -> the Ask card. One client at a time. */
function sendRequirementNote(notes, target) {
  return askRequest(async () => {
    stopPlayer();
    if (target === "main") $("#mic-live").textContent = "Sarvam is listening…";
    const form = new FormData();
    notes.forEach((n) => form.append("files", n.blob, n.name));
    form.append("kind", "requirement");
    const res = await api("/api/notes", {
      method: "POST", form, timeout: VOICE_UPLOAD_MS + (notes.length - 1) * PER_NOTE_MS,
    });
    if (target === "main") $("#mic-live").textContent = "";
    if (!res.ok) return res;
    const list = Array.isArray(res.data) ? res.data : [res.data];
    const i = list.findIndex((item) => item && !item.error);
    if (i < 0) return { ok: false, error: friendly(list[0] && list[0].error) };
    if (list.length > 1) toast("Showing the first client — ask for one client at a time");
    $("#ask-input").value = list[i].transcript_en || "";
    return { ok: true, data: { ...list[i], audio_url: notes[i].audioUrl } };
  }, () => sendNotes(notes, "requirement", target));
}

/** Say a fix (live): recording -> /api/stt -> the English words -> /amend. */
async function amendByVoice(blob, name) {
  const r = state.result;
  if (!r || r.kind !== "listing") { toast("Make a listing first"); return; }
  let text = "";
  await guarded(async () => {
    const epoch = state.epoch;
    const box = $("#fix-text");
    if (box) { box.value = ""; box.placeholder = "Sarvam is listening to your fix…"; }
    const form = new FormData();
    form.append("file", blob, name);
    const res = await api("/api/stt", { method: "POST", form, timeout: VOICE_UPLOAD_MS });
    if (stale(epoch) || state.result !== r) return;
    if (box) box.placeholder = "Type a fix, e.g. rent 27 thousand";
    if (!res.ok) { showChitAlert(res.error, "say-fix"); return; }
    text = String((res.data && res.data.transcript_en) || "").trim();
    if (!text) { showChitAlert(VOICE_ERRORS.empty, "say-fix"); return; }
    if (box) box.value = text;
  });
  if (text) amend(text, "say-fix");
}

/** "Upload voice notes": several audio files -> one chit each. */
function uploadNotes(fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  if (!live()) { toast("Uploading voice notes needs a Sarvam key in .env. Try a sample."); return; }
  const audioFiles = files.filter((f) => (f.type || "").startsWith("audio/") || AUDIO_NAME.test(f.name));
  const usable = audioFiles.filter((f) => f.size > 0 && f.size <= MAX_NOTE_BYTES).slice(0, MAX_NOTES);
  const skipped = files.length - usable.length;
  if (!usable.length) { toast("Pick audio files (m4a, mp3, wav, ogg, webm) under 25 MB"); return; }
  if (skipped) toast(`Skipped ${skipped} file${skipped === 1 ? "" : "s"} (not audio, too big, or over ${MAX_NOTES})`);
  const notes = usable.map((f) => ({ blob: f, name: f.name, file: true, audioUrl: URL.createObjectURL(f) }));
  sendNotes(notes, "listing", "upload");
}

/** Real waveform from the recording stream (main mic only; skipped for reduced motion). */
function startLevels(r) {
  if (r.target !== "main" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return;
  try {
    const ctx = new Ctx();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 64;
    ctx.createMediaStreamSource(r.stream).connect(analyser);
    const data = new Uint8Array(analyser.frequencyBinCount);
    const box = $("#wave");
    box.classList.remove("idle");
    levels.ctx = ctx;
    const draw = () => {
      if (recording !== r) return;
      analyser.getByteFrequencyData(data);
      Array.from(box.children).forEach((bar, i) => {
        bar.style.setProperty("--lv", (0.14 + (data[i % data.length] / 255) * 0.86).toFixed(3));   // real mic level (Web Audio)
      });
      levels.raf = requestAnimationFrame(draw);
    };
    draw();
  } catch (err) {
    console.warn("[cheeti voice] no waveform:", err);
  }
}

function stopLevels() {
  cancelAnimationFrame(levels.raf);
  if (levels.ctx) { try { levels.ctx.close(); } catch (_) { /* closed */ } }
  levels.ctx = null;
}

// ------------------------------------------------------------------ freshness (M9)

/** Whole days from an ISO date (YYYY-MM-DD) to today on this device, or null. */
function daysSince(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  if (!m) return null;
  const now = new Date();
  const then = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return Math.max(0, Math.round((Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) - then) / 864e5));
}

function listedText(days) {
  if (days === null) return "";
  if (days === 0) return "Listed today";
  return days === 1 ? "Listed yesterday" : `Listed ${days} days ago`;
}

const CHIP = "text-[11px] font-bold rounded-full px-2 py-0.5 border whitespace-nowrap";

/** "Listed 3 days ago" + amber "16 days old — still free?" or grey "Rented" / "Sold". */
function freshnessChips(L) {
  if (!L) return "";
  const days = daysSince(L.listed_on);
  if (L.status === "closed") {
    return `<span class="${CHIP} border-slate-300 bg-slate-100 text-slate-600">${L.deal === "sale" ? "Sold" : "Rented"}</span>`;
  }
  const listed = days === null ? "" : `<span class="${CHIP} border-slate-200 text-slate-500">${esc(listedText(days))}</span>`;
  const stale = days !== null && days > STALE_DAYS
    ? `<span class="${CHIP} border-amber-300 bg-amber-100 text-amber-800">${days} days old — still free?</span>` : "";
  return `${listed}${stale}`;
}

// ------------------------------------------------------------------ side lists

/** One saved listing as a paper slip: what + where + price, freshness, and one-tap status buttons. */
function listingRow(L) {
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const price = amount ? (sale ? `₹${money(amount)}` : `₹${inr(amount)}/month`) : (sale ? "Price not said" : "Rent not said");
  const closed = L.status === "closed";
  const what = `${L.bhk ? `${L.bhk}BHK` : "Flat"} · ${L.locality || "Area?"}`;
  const doneWord = sale ? "sold" : "rented";
  const status = closed
    ? `<button type="button" class="btn-outline" data-action="inv-status" data-id="${esc(L.id)}" data-cmd="available again">${icon("undo", "w-4 h-4")} Available again</button>`
    : `<button type="button" class="btn-ink" data-action="inv-status" data-id="${esc(L.id)}" data-cmd="${sale ? "sold" : "rented out"}">${icon("check", "w-4 h-4")} Mark ${doneWord}</button>`;
  return `
    <li class="inv-slip${closed ? " closed" : ""}" data-listing="${esc(L.id)}">
      ${closed ? `<span class="rubber" aria-hidden="true">${sale ? "SOLD" : "RENTED"}</span>` : ""}
      <div class="flex items-start justify-between gap-2">
        <p class="inv-title min-w-0">${esc(what)}</p>
        <span class="id-tag flex-none">${esc(L.id)}</span>
      </div>
      <p class="inv-price mt-1">${esc(price)} <span class="font-normal text-slate-500">· ${sale ? "For sale" : "For rent"}</span></p>
      <div class="mt-2 flex flex-wrap items-center gap-1.5">${freshnessChips(L)}</div>
      <div class="inv-actions">
        ${status}
        <button type="button" class="btn-outline" data-action="share-card" data-id="${esc(L.id)}" aria-label="Make a share card image for ${esc(what)}">${icon("image", "w-4 h-4")} Share card</button>
      </div>
    </li>`;
}

// ------------------------------------------------------------------ inventory updates (M9)

function listingTitle(L) {
  if (!L) return "";
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const price = amount ? (sale ? ` ₹${money(amount)}` : ` ₹${inr(amount)}`) : "";
  return `${L.locality || "Area?"}${L.bhk ? ` ${L.bhk}BHK` : ""}${price}`;
}

function showUpdateCard(html) {
  showTab("inventory");
  const card = $("#update-card");
  card.innerHTML = html;
  card.hidden = false;
  if (window.matchMedia("(max-width: 1023px)").matches) scrollToEl(card, "center");
}

function updateShell(inner) {
  return `
    <article class="rounded-2xl bg-bone p-4">
      <div class="flex items-center justify-between gap-2">
        <p class="eyebrow">What changed</p>
        <button type="button" class="icon-btn -mr-2" data-action="update-close" aria-label="Close the update">${icon("close", "w-5 h-5")}</button>
      </div>
      ${inner}
    </article>`;
}

function updateSkeleton() {
  return updateShell(`<div class="mt-3 space-y-2" aria-busy="true" aria-label="Updating your listings">
    <span class="sk block h-8 w-2/3"></span><span class="sk block h-4 w-full"></span><span class="sk block h-4 w-4/5"></span></div>`);
}

function showUpdateError(message, retry) {
  state.updateRetry = retry;
  showUpdateCard(updateShell(`
    <div class="mt-3" role="alert">
      <p class="text-sm font-semibold">${esc(friendly(message))}</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <button type="button" class="btn-outline" data-action="update-retry">${icon("retry", "w-4 h-4")} Retry</button>
        <button type="button" class="btn-outline" data-action="update-example">Try an example</button>
      </div>
    </div>`));
}

const UPDATE_HEAD = {
  closed: (L) => `✓ Marked ${L && L.deal === "sale" ? "sold" : "rented"}`,
  reopened: () => "✓ Available again",
  amended: (L, out) => (out.changes.length ? "✓ Updated" : "Nothing changed"),
  ask: () => "Which listing?",
  not_found: () => "Couldn't find it",
};

function changeRow(c) {
  const show = (v) => (v === null || v === undefined ? "not said" : display(c.field, v));
  return `<li class="text-sm"><span class="text-slate-500">${esc(c.label)}:</span>
    <s class="text-slate-400">${esc(show(c.old))}</s> → <b>${esc(show(c.new))}</b></li>`;
}

function updateHTML(out) {
  const L = out.listing;
  const head = (UPDATE_HEAD[out.action] || UPDATE_HEAD.not_found)(L, out);
  const which = L ? `<p class="mt-1 text-sm"><span class="text-slate-500 font-semibold">${esc(L.id)}</span> ${esc(listingTitle(L))} ${freshnessChips(L)}</p>` : "";
  const changes = out.changes.length ? `<ul class="mt-3 space-y-1">${out.changes.map(changeRow).join("")}</ul>` : "";
  const options = out.options.length ? `<div class="mt-3 flex flex-wrap gap-2">${out.options.map((o) => `
      <button type="button" class="btn-outline" data-action="update-pick" data-id="${esc(o.id)}">
        <b>${esc(o.id)}</b> <span class="font-normal">${esc(o.title)}</span></button>`).join("")}</div>` : "";
  const say = out.say || {};
  return updateShell(`
    <h4 class="font-display text-[1.6rem] leading-none mt-1">${esc(head)}</h4>
    ${which}
    ${changes}
    <p class="mt-3 text-sm text-slate-700">${esc(say.en || "")}</p>
    ${say.te ? `<p class="mt-1 text-sm italic text-slate-500">“${esc(say.te)}”</p>` : ""}
    ${options}
    <div class="mt-4 flex flex-wrap gap-2">
      <button type="button" class="btn-outline" data-action="update-hear" aria-label="Hear what changed">${icon("speaker", "w-4 h-4")} <span>Hear it</span></button>
    </div>`);
}

/** Typed or spoken update -> /api/command. `alt` is tried if the first text finds nothing. */
function runCommand(text, alt = null) {
  state.updateRetry = () => runCommand(text, alt);
  return guarded(async () => {
    state.lastCommand = text;
    showUpdateCard(updateSkeleton());
    let res = await api("/api/command", { method: "POST", body: { text } });
    if (res.ok && res.data.action === "not_found" && alt && alt !== text) {
      const second = await api("/api/command", { method: "POST", body: { text: alt } });
      if (second.ok && second.data.action !== "not_found") { res = second; state.lastCommand = alt; }
    }
    if (!res.ok) { showUpdateError(res.error, () => runCommand(text, alt)); return; }
    state.update = res.data;
    showUpdateCard(updateHTML(res.data));
    const changedSomething = ["closed", "reopened"].includes(res.data.action)
      || (res.data.action === "amended" && (res.data.changes || []).length);
    if (changedSomething) toast(UPDATE_HEAD[res.data.action](res.data.listing, res.data).replace("✓ ", ""));
    if (["closed", "reopened", "amended"].includes(res.data.action)) loadLists();
  });
}

/** Spoken update (live): recording -> /api/stt -> /api/command (English words, then romanized). */
async function commandByVoice(blob, name) {
  let heard = null;
  await guarded(async () => {
    showUpdateCard(updateSkeleton());
    const box = $("#update-input");
    box.value = "";
    box.placeholder = "Sarvam is listening…";
    const form = new FormData();
    form.append("file", blob, name);
    const res = await api("/api/stt", { method: "POST", form, timeout: VOICE_UPLOAD_MS });
    box.placeholder = "Kondapur 2BHK rented out";
    if (!res.ok) { showUpdateError(res.error, () => commandByVoice(blob, name)); return; }
    const en = String((res.data && res.data.transcript_en) || "").trim();
    if (!en) { showUpdateError(VOICE_ERRORS.empty, () => listen("update")); return; }
    box.value = en;
    heard = { en, original: String(res.data.transcript_original || "").trim() };
  });
  if (heard) runCommand(heard.en, heard.original);
}

function closeUpdate() {
  const card = $("#update-card");
  card.hidden = true;
  card.innerHTML = "";
  state.update = null;
}

/** Play Sarvam voice (Telugu, then English) in live mode; the device voice (English) otherwise. */
async function sayAloud(te, en, action, label) {
  pauseAudio();
  if (!live()) { deviceSay(en || te); return; }
  if (player) { stopPlayer(); return; }
  if ("speechSynthesis" in window && window.speechSynthesis.speaking) { window.speechSynthesis.cancel(); return; }
  if (state.hearing) return;
  state.hearing = true;
  const setLabel = (text) => {
    document.querySelectorAll(`[data-action="${action}"] span`).forEach((span) => { span.textContent = text; });
  };
  setLabel("Loading…");
  try {
    for (const [text, language] of [[te, "te"], [en, "en"]].filter(([t]) => t && t.trim())) {
      const url = await ttsUrl(text, language);
      if (!url) continue;
      const played = await playUrl(url);
      if (played === true) return;
      if (played === "blocked") { toast(`Tap ${label} again to play`); return; }
    }
    toast("Sarvam voice isn't available — using the device voice");
    deviceSay(en || te);
  } finally {
    state.hearing = false;
    setLabel(label);
  }
}

// ------------------------------------------------------------------ today's brief (M9)

function briefChips(s) {
  const chip = (text, cls) => `<span class="${CHIP} ${cls}">${esc(text)}</span>`;
  return [
    chip(`${s.active} active`, "border-ink bg-saffron text-ink"),
    chip(`${s.new_today} new today`, "border-paper bg-paper text-ink"),
    s.stale ? chip(`${s.stale} stale — still free?`, "border-amber-300 bg-amber-100 text-amber-800") : "",
    s.closed ? chip(`${s.closed} closed`, "border-slate-300 bg-slate-100 text-slate-600") : "",
  ].join("");
}

async function loadBrief() {
  const res = await api("/api/brief");
  if (!res.ok) return null;
  state.brief = res.data;
  $("#brief-stats").innerHTML = briefChips(res.data.stats);
  return res.data;
}

async function playBrief() {
  const b = (await loadBrief()) || state.brief;
  if (!b) { toast("Couldn't make today's brief. Try again."); return; }
  const box = $("#brief-text");
  box.textContent = live() ? b.text_te : b.text_en;
  box.hidden = false;
  briefSpeaking(true);
  await sayAloud(b.text_te, b.text_en, "brief", "Today's brief");
  watchBriefVoice();
}

/** Show the brief's waveform while it is being spoken (fx.js animates it). */
function briefSpeaking(on) {
  const wave = $("#brief-wave");
  if (wave) wave.hidden = !on;
  document.dispatchEvent(new CustomEvent("cheeti:brief", { detail: { on } }));
}

let briefTimer = 0;
/** Hide the waveform once neither the Sarvam audio nor the device voice is playing. */
function watchBriefVoice() {
  clearInterval(briefTimer);
  let quiet = 0;
  briefTimer = setInterval(() => {
    const synth = "speechSynthesis" in window && (window.speechSynthesis.speaking || window.speechSynthesis.pending);
    const audio = player && !player.paused && !player.ended;
    quiet = synth || audio || state.hearing ? 0 : quiet + 1;
    if (quiet >= 2) { clearInterval(briefTimer); briefSpeaking(false); }
  }, 300);
}

function clientRow(c) {
  const need = [
    c.bhk && c.bhk.length ? `${c.bhk.join("/")}BHK` : null,
    (c.localities || []).join(", ") || "any area",
    c.budget ? `₹${money(c.budget)}` : null,
    c.parking === "car" ? "car parking" : null,
  ].filter(Boolean).join(" · ");
  return `
    <li class="py-2.5 flex items-center gap-3">
      <span class="avatar w-9 h-9 rounded-full flex items-center justify-center text-[11px] font-bold flex-none" style="background:${colourFor(c.name)}" aria-hidden="true">${esc(initials(c.name))}</span>
      <div class="min-w-0">
        <p class="text-sm font-semibold truncate">${esc(c.name)}</p>
        <p class="text-xs text-slate-500 truncate">${c.deal === "sale" ? "Buy" : "Rent"} · ${esc(need)}</p>
      </div>
    </li>`;
}

async function loadLists() {
  const [listings, clients] = await Promise.all([api("/api/listings"), api("/api/clients")]);
  if (listings.ok) {
    state.listings = listings.data;
    $("#listings-count").textContent = `(${listings.data.length})`;
    $("#listings-list").innerHTML = listings.data.map(listingRow).join("") || '<li class="py-3 text-sm text-slate-500">No listings yet.</li>';
  } else {
    $("#listings-list").innerHTML = `<li class="py-3 text-sm text-slate-500">${esc(listings.error)}</li>`;
  }
  if (clients.ok) {
    $("#clients-count").textContent = `(${clients.data.length})`;
    $("#clients-list").innerHTML = clients.data.map(clientRow).join("");
  }
  loadBrief();
}

// ------------------------------------------------------------------ group inbox (M10)

const INBOX_TIMEOUT_MS = 90000;    // a .zip with voice notes can take a while
const MAX_CHAT_BYTES = 20 * 1024 * 1024;
const CHAT_NAME = /\.(txt|zip)$/i;

function plural(n, word) {
  const v = Number(n) || 0;
  return `${v} ${word}${v === 1 ? "" : "s"}`;
}

const CLOSE_ICON = '<svg viewBox="0 0 24 24" class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';

function inboxEmpty() {
  return `
    <div class="guide">
      <p class="eyebrow">No chat imported yet</p>
      <p class="guide-say">Forty messages of “2BHK available, DM” become a handful of clean cards.</p>
      <p class="mt-3 text-sm text-slate-600">One card per flat — reposts of the same flat merge into one, with “Seen 3×”. Client requirements are matched against your clients.</p>
      <button type="button" class="btn-solid mt-5" data-action="inbox-sample">Try a sample group chat</button>
    </div>`;
}

function inboxSkeleton() {
  const card = `<div class="rounded-2xl border-2 border-ink/20 p-4"><div class="sk h-6 w-2/3"></div>
    <div class="sk h-4 w-1/2 mt-2"></div><div class="sk h-12 w-full mt-3"></div></div>`;
  return `
    <div aria-busy="true" aria-label="Reading the group chat">
      <div class="flex flex-wrap gap-1.5"><span class="sk h-6 w-24"></span><span class="sk h-6 w-20"></span><span class="sk h-6 w-28"></span></div>
      <div class="mt-4 grid gap-3 sm:grid-cols-2">${card}${card}${card}${card}</div>
    </div>`;
}

function inboxError(message) {
  return `
    <div class="guide" role="alert">
      <p class="eyebrow">That chat didn't go through</p>
      <p class="guide-say">${esc(message)}</p>
      <div class="mt-5 flex flex-wrap gap-2">
        <button type="button" class="btn-solid" data-action="inbox-retry">${icon("retry", "w-4 h-4")} Retry</button>
        <button type="button" class="btn-outline" data-action="inbox-sample">Try a sample group chat</button>
      </div>
    </div>`;
}

/** "13 messages · 7 listings · 2 reposts merged · 1 client requirement · 1 voice note skipped". */
function inboxSummary(s, t) {
  const chip = (text, cls = "border-ink bg-paper text-ink") => `<span class="${CHIP} ${cls}">${esc(text)}</span>`;
  return [
    chip(plural(s.messages, "message")),
    chip(plural(s.listings_found, "listing"), "border-ink bg-saffron text-ink"),
    s.duplicates_merged ? chip(`${plural(s.duplicates_merged, "repost")} merged`) : "",
    chip(plural(s.requirements, "client requirement")),
    s.voice_notes_skipped ? chip(`${plural(s.voice_notes_skipped, "voice note")} skipped`, "border-slate-300 bg-slate-100 text-slate-600") : "",
    t && t.total !== undefined ? chip(`Total ${ms(t.total)}`, "border-slate-200 text-slate-500") : "",
  ].join("");
}

/** "Seen 3× · 2 brokers" (saffron when the flat was posted more than once). */
function seenBadge(item) {
  const seen = Number(item.seen_count) || 1;
  const cls = seen > 1 ? "border-ink bg-saffron text-ink" : "border-slate-200 text-slate-500";
  return `<span class="${CHIP} ${cls}">Seen ${seen}× · ${esc(plural(item.broker_count || 1, "broker"))}</span>`;
}

function inboxTopMatch(item) {
  const top = (item.matches || [])[0];
  if (!top) return '<p class="mt-3 text-xs text-slate-500">No saved client fits yet (score 50+).</p>';
  const sample = /\(sample\)/i.test(top.name) ? '<span class="text-xs font-normal text-slate-500"> (sample)</span>' : "";
  const first = display("name", top.name);
  return `
    <div class="mt-3 flex items-center gap-2 rounded-xl border border-slate-200 bg-white/70 p-2">
      <span class="avatar w-10 h-10 rounded-full flex items-center justify-center text-[11px] font-bold flex-none" style="background:${colourFor(top.name)}" aria-hidden="true">${esc(initials(top.name))}</span>
      <div class="min-w-0 flex-1">
        <p class="text-sm font-semibold truncate">${esc(first)}${sample}</p>
        <p class="text-xs text-slate-500">Top match · score ${esc(top.score)}</p>
      </div>
      <a href="${esc(top.whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline !px-3 !min-h-[44px] flex-none text-sm"
         data-toast="Opening WhatsApp" aria-label="Send to ${esc(first)} on WhatsApp">${icon("chat", "w-5 h-5")} WhatsApp</a>
    </div>`;
}

function inboxListingHTML(item) {
  const h = headline(item);
  const checks = (item.fields || []).filter((f) => f.status === "yellow" || f.status === "red").length;
  return `
    <li class="inv-slip flex flex-col" data-seen="${esc(item.seen_count || 1)}">
      <div class="flex flex-wrap items-center gap-1.5">
        ${seenBadge(item)}
        ${checks ? `<span class="${CHIP} border-amber-300 bg-amber-100 text-amber-800">${checks} to check</span>` : ""}
        <span class="id-tag ml-auto">${esc(item.id || "")}</span>
      </div>
      <div class="mt-2 flex items-start justify-between gap-2">
        <div class="min-w-0">
          <p class="eyebrow">${esc(h.pill)}</p>
          <h4 class="inv-title break-words">${esc(h.title)}</h4>
        </div>
        <p class="inv-price flex-none text-right">${esc(h.big)}${h.small ? `<span class="block text-xs font-normal text-slate-500 mt-0.5">${esc(h.small)}</span>` : ""}</p>
      </div>
      ${inboxTopMatch(item)}
      <div class="mt-auto pt-3 grid grid-cols-2 gap-2">
        <button type="button" class="btn-ink !px-3 text-sm" data-action="inbox-open" data-id="${esc(item.id)}" aria-label="Open ${esc(h.title)} as a full listing">Open listing</button>
        <button type="button" class="btn-outline !px-3 text-sm" data-action="share-card" data-id="${esc(item.id)}" aria-label="Share card image for ${esc(h.title)}">${icon("image", "w-4 h-4")} Share card</button>
      </div>
    </li>`;
}

function inboxRequirementHTML(r, i) {
  const h = headline(r);
  const matches = r.matches || [];
  const rows = matches.map((m) => `
    <li class="flex items-center gap-2 py-2">
      <span class="text-xs font-semibold text-slate-500 w-10 flex-none">${esc(m.listing_id)}</span>
      <div class="min-w-0 flex-1">
        <p class="text-sm font-semibold truncate">${esc(m.title)}</p>
        <p class="text-xs text-slate-600">Score ${esc(m.score)}</p>
      </div>
      <a href="${esc(m.whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline !px-3 !min-h-[44px] flex-none"
         data-toast="Opening WhatsApp" aria-label="Send ${esc(m.title)} on WhatsApp">${icon("chat", "w-5 h-5")}</a>
    </li>`).join("");
  return `
    <li class="rounded-2xl border border-saffron bg-saffron/15 p-4 min-w-0">
      <p class="eyebrow">${esc(h.pill)}</p>
      <h4 class="inv-title break-words">${esc(h.title)}</h4>
      <p class="font-num text-xl leading-none mt-1">${esc(h.big)} <span class="font-sans text-xs text-slate-600">${esc(h.small)}</span></p>
      ${rows ? `<p class="eyebrow mt-3">${esc(plural(matches.length, "flat"))} fit</p><ul class="divide-y divide-ink/10">${rows}</ul>`
        : '<p class="mt-3 text-sm">No listing fits yet (score 50+).</p>'}
      <button type="button" class="btn-outline w-full mt-3 text-sm" data-action="inbox-ask" data-index="${i}">Open in Find for a client</button>
    </li>`;
}

function inboxHTML(d) {
  const notes = (d.notes || []).map((n) => `<li>${esc(n)}</li>`).join("");
  const listings = (d.listings || []).map(inboxListingHTML).join("");
  const reqs = (d.requirements || []).map(inboxRequirementHTML).join("");
  return `
    <div class="guide">
      <div class="flex items-start justify-between gap-2">
        <div class="flex flex-wrap gap-1.5" aria-label="Import summary">${inboxSummary(d.summary || {}, d.timings_ms)}</div>
        <button type="button" class="icon-btn -mr-2 -mt-2 flex-none" data-action="inbox-close" aria-label="Close the group inbox">${CLOSE_ICON}</button>
      </div>
      ${notes ? `<ul class="mt-2 space-y-0.5 text-xs text-slate-600 list-disc pl-4">${notes}</ul>` : ""}
      ${listings ? `<p class="eyebrow mt-6">${esc(plural(d.listings.length, "unique listing"))} · saved to My inventory</p>
        <ul class="mt-4 grid gap-4 sm:grid-cols-2">${listings}</ul>` : ""}
      ${reqs ? `<p class="eyebrow mt-6">Client requirements</p><ul class="mt-3 grid gap-3 sm:grid-cols-2">${reqs}</ul>` : ""}
    </div>`;
}

/** Run one import into the inbox card: skeleton -> cards, or an error with Retry. */
async function inboxRequest(request, retry) {
  if (state.inboxBusy) { toast("Still reading the last chat…"); return; }
  state.inboxRetry = retry;
  state.inboxBusy = true;
  const epoch = state.inboxEpoch;
  const slot = $("#inbox-results");
  slot.innerHTML = inboxSkeleton();
  try {
    const res = await request();
    if (epoch !== state.inboxEpoch) return;
    if (!res.ok) { slot.innerHTML = inboxError(res.error); return; }
    state.inbox = res.data;
    slot.innerHTML = inboxHTML(res.data);
    rendered(slot, { fresh: true, inbox: true });
    const n = (res.data.listings || []).length;
    if (n) toast(`${plural(n, "listing")} saved`, { tab: "inventory", label: "Saved to My inventory →" });
    loadLists();
  } finally {
    state.inboxBusy = false;
  }
}

function runInboxSample() {
  showTab("inbox");
  if (window.matchMedia("(max-width: 1023px)").matches) scrollToEl($("#inbox-results"));
  return inboxRequest(() => api("/api/samples/group/run", { method: "POST", timeout: INBOX_TIMEOUT_MS }), runInboxSample);
}

function importChat(file) {
  if (!file) return;
  if (!CHAT_NAME.test(file.name || "")) { toast("Pick the WhatsApp export: a .txt or .zip file"); return; }
  if (!file.size || file.size > MAX_CHAT_BYTES) { toast("That file is empty or too big (max 20 MB)"); return; }
  inboxRequest(() => {
    const form = new FormData();
    form.append("file", file, file.name);
    return api("/api/import/whatsapp", { method: "POST", form, timeout: INBOX_TIMEOUT_MS });
  }, () => importChat(file));
}

function closeInbox() {
  state.inboxEpoch += 1;
  state.inbox = null;
  state.inboxRetry = null;
  $("#inbox-results").innerHTML = inboxEmpty();
}

/** Open = the full listing card (chit + matches), the same as a spoken listing. */
function openInboxListing(id) {
  const item = state.inbox && (state.inbox.listings || []).find((x) => x.id === id);
  if (!item) return;
  state.epoch += 1;            // a request still in flight must not replace this card
  state.via = "group message";
  state.lastAction = null;
  accept({ ok: true, data: item }, { announce: false });
  scrollToEl($("#story"));
}

function openInboxRequirement(index) {
  const r = state.inbox && (state.inbox.requirements || [])[index];
  if (!r) return;
  state.askEpoch += 1;
  state.askRetry = null;
  $("#ask-input").value = r.transcript_en || "";
  acceptAsk({ ok: true, data: r });
  scrollToAsk();
}

/** A fix to an opened inbox listing shows on its inbox card too. */
function syncInbox(result) {
  if (!state.inbox || !result || result.kind !== "listing") return;
  const list = state.inbox.listings || [];
  const i = list.findIndex((x) => x.id === result.id);
  if (i < 0) return;
  list[i] = { ...result, seen_count: list[i].seen_count, broker_count: list[i].broker_count };
  $("#inbox-results").innerHTML = inboxHTML(state.inbox);
}

// ------------------------------------------------------------------ share card image (M10)

// A 1080×1080 PNG drawn on <canvas>. Only listing facts: never the owner name or a phone number.
const CARD_PX = 1080;
const CARD_FIELDS = ["area_sqft", "floor", "furnishing", "parking", "tenant", "facing", "available_from", "deposit"];
const CARD_INK = "#16130F";
const CARD_CREAM = "#F3EDE3";
const CARD_PAPER = "#FFFDF8";
const CARD_TOMATO = "#FF4A1C";
const CARD_SAFFRON = "#FFB21E";
const CARD_DISPLAY = '"Bricolage Grotesque", "Arial Black", Impact, sans-serif';
const CARD_SANS = '"Geist", "Segoe UI", Roboto, Arial, sans-serif';
const LOGO_PATHS = [
  ["M7 3h18v24l-3-2-3 2-3-2-3 2-3-2-3 2z", CARD_PAPER],   // the paper slip
];

/** The listing behind a share-card button: open chit, group inbox, or My listings. */
function findListing(id) {
  const r = state.result;
  if (r && r.kind === "listing" && r.id === id) return { ...r.listing, id };
  const fromInbox = state.inbox && (state.inbox.listings || []).find((x) => x.id === id);
  if (fromInbox) return { ...fromInbox.listing, id };
  return state.listings.find((L) => L.id === id) || null;
}

/** Up to 5 short chips: "1,200 sq ft", "3rd floor", "Semi-furnished", ... */
function cardChips(L) {
  return CARD_FIELDS.map((f) => {
    if (f === "available_from" && L.available_from) return `From ${shortDate(L.available_from)}`;
    if (f === "deposit" && L.deposit) return `Deposit ₹${money(L.deposit)}`;
    return display(f, L[f]);
  }).filter(Boolean).slice(0, 5);
}

function cardText(L) {
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const type = (L.property_type || "flat") === "flat" ? "Flat" : choiceLabel("property_type", L.property_type);
  return {
    deal: sale ? "FOR SALE" : "FOR RENT",
    what: L.bhk ? `${L.bhk}BHK` : type,
    place: L.locality || "Hyderabad",
    amount: amount ? `₹${sale ? money(amount) : inr(amount)}` : (sale ? "Price on request" : "Rent on request"),
    per: !sale && amount ? "/month" : "",
  };
}

/** Largest font size (down to `min`) at which the text fits the width. */
function fitFont(ctx, text, maxWidth, size, family, min = 48) {
  let s = size;
  ctx.font = `800 ${s}px ${family}`;
  while (s > min && ctx.measureText(text).width > maxWidth) {
    s -= 4;
    ctx.font = `800 ${s}px ${family}`;
  }
  return s;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function drawLogo(ctx, x, y, scale) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(scale, scale);
  ctx.lineWidth = 2;
  ctx.lineJoin = "round";
  ctx.strokeStyle = CARD_INK;
  for (const [d, fill] of LOGO_PATHS) {
    const p = new Path2D(d);
    ctx.fillStyle = fill;
    ctx.fill(p);
    ctx.stroke(p);
  }
  ctx.lineWidth = 2;
  ctx.lineCap = "round";
  ctx.stroke(new Path2D("M11 10h10M11 14h10M11 18h6"));
  ctx.fillStyle = CARD_TOMATO;
  ctx.beginPath();
  ctx.arc(22, 21, 4, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function drawChips(ctx, chips, left, top, maxRight) {
  const h = 62;
  let x = left;
  let y = top;
  ctx.font = `700 32px ${CARD_SANS}`;
  ctx.textBaseline = "middle";
  for (const text of chips) {
    const w = ctx.measureText(text).width + 52;
    if (x + w > maxRight) {
      x = left;
      y += h + 14;
      if (y > top + h + 14) break;   // two rows at most
    }
    roundRect(ctx, x, y, w, h, h / 2);
    ctx.fillStyle = CARD_CREAM;
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = CARD_INK;
    ctx.stroke();
    ctx.fillStyle = CARD_INK;
    ctx.fillText(text, x + 26, y + h / 2 + 2);
    x += w + 14;
  }
  ctx.textBaseline = "alphabetic";
}

/** Draw the card on a new canvas. */
async function drawShareCard(L) {
  try {
    await Promise.all([document.fonts.load(`800 200px ${CARD_DISPLAY}`), document.fonts.load(`700 32px ${CARD_SANS}`)]);
  } catch (_) { /* fallback fonts are fine */ }
  const canvas = document.createElement("canvas");
  canvas.width = CARD_PX;
  canvas.height = CARD_PX;
  const ctx = canvas.getContext("2d");
  const t = cardText(L);
  const left = 120;
  const width = 840;

  ctx.fillStyle = CARD_CREAM;
  ctx.fillRect(0, 0, CARD_PX, CARD_PX);
  roundRect(ctx, 78, 78, 944, 944, 44);          // offset shadow
  ctx.fillStyle = CARD_INK;
  ctx.fill();
  roundRect(ctx, 60, 60, 944, 944, 44);          // the card
  ctx.fillStyle = CARD_PAPER;
  ctx.fill();
  ctx.save();
  ctx.clip();
  ctx.fillStyle = CARD_INK;                       // bottom strip
  ctx.fillRect(60, 900, 944, 110);
  ctx.restore();
  roundRect(ctx, 60, 60, 944, 944, 44);
  ctx.lineWidth = 8;
  ctx.strokeStyle = CARD_INK;
  ctx.stroke();

  // Deal pill + logo
  ctx.font = `700 34px ${CARD_SANS}`;
  const pillW = ctx.measureText(t.deal).width + 56;
  roundRect(ctx, left, 120, pillW, 64, 32);
  ctx.fillStyle = CARD_INK;
  ctx.fill();
  ctx.fillStyle = CARD_CREAM;
  ctx.textBaseline = "middle";
  ctx.fillText(t.deal, left + 28, 154);
  ctx.textBaseline = "alphabetic";
  drawLogo(ctx, 856, 108, 3.4);

  // BHK, locality, rent / price
  fitFont(ctx, t.what.toUpperCase(), width, 230, CARD_DISPLAY);
  ctx.fillStyle = CARD_INK;
  ctx.fillText(t.what.toUpperCase(), left, 430);
  fitFont(ctx, t.place.toUpperCase(), width, 150, CARD_DISPLAY);
  ctx.fillStyle = CARD_TOMATO;
  ctx.fillText(t.place.toUpperCase(), left, 580);
  ctx.font = `700 40px ${CARD_SANS}`;
  const perW = t.per ? ctx.measureText(t.per).width + 16 : 0;
  fitFont(ctx, t.amount, width - perW, 130, CARD_DISPLAY);
  ctx.fillStyle = CARD_INK;
  ctx.fillText(t.amount, left, 730);
  if (t.per) {
    const amountW = ctx.measureText(t.amount).width;
    ctx.font = `700 40px ${CARD_SANS}`;
    ctx.fillStyle = "#55483F";
    ctx.fillText(t.per, left + amountW + 16, 730);
  }

  drawChips(ctx, cardChips(L), left, 762, left + width);

  // Footer
  ctx.font = `700 36px ${CARD_SANS}`;
  ctx.fillStyle = CARD_CREAM;
  ctx.fillText("Listed by voice on Cheeti", left, 968);
  ctx.font = `800 56px ${CARD_DISPLAY}`;
  ctx.fillStyle = CARD_SAFFRON;
  ctx.textAlign = "right";
  ctx.fillText("Cheeti", left + width, 974);
  ctx.textAlign = "left";
  return canvas;
}

function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

/** 🖼️ Share card: phones share the PNG (when the browser can), everything else downloads it. */
async function shareCard(id) {
  const L = findListing(id);
  if (!L) { toast("Open the listing first"); return; }
  let blob = null;
  try {
    const canvas = await drawShareCard(L);
    blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
  } catch (err) {
    console.warn("[cheeti] share card failed:", err);
  }
  if (!blob) { toast("Couldn't draw the share card. Try again."); return; }
  const name = `cheeti-${String(L.id || "listing").toLowerCase()}.png`;
  const t = cardText(L);
  const phone = window.matchMedia("(pointer: coarse)").matches;
  if (phone && navigator.canShare && typeof File === "function") {
    const file = new File([blob], name, { type: "image/png" });
    if (navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: `${t.what} ${t.deal.toLowerCase()} · ${t.place}` });
        return;
      } catch (err) {
        if (err && err.name === "AbortError") return;   // the broker closed the share sheet
        console.warn("[cheeti] share sheet failed, downloading instead:", err);
      }
    }
  }
  downloadBlob(blob, name);
  toast("Share card saved");
}

// ------------------------------------------------------------------ workspace tabs

/** Show one workspace tab. Panels stay in the DOM (hidden), so every tab keeps its state. */
function showTab(name, { focus = false, hash = true } = {}) {
  const tab = TABS.includes(name) ? name : "new";
  const changed = tab !== state.tab;
  state.tab = tab;
  TABS.forEach((t) => {
    const button = $(`#tab-${t}`);
    const panel = $(`#panel-${t}`);
    const on = t === tab;
    button.setAttribute("aria-selected", String(on));
    button.tabIndex = on ? 0 : -1;
    panel.hidden = !on;
  });
  if (focus) $(`#tab-${tab}`).focus();
  if (hash && changed && location.hash !== `#${tab}`) {
    try { history.replaceState(null, "", `#${tab}`); } catch (_) { /* file:// or sandbox */ }
  }
  syncBottomBar();
  if (changed) document.dispatchEvent(new CustomEvent("cheeti:tab", { detail: { tab } }));
}

/** Open a tab from a link, button or toast, and bring it into view. */
function gotoTab(name) {
  showTab(name);
  scrollToEl($("#app"));
}

/** Arrow keys / Home / End move between tabs (WAI-ARIA tabs pattern, automatic activation). */
function onTabKey(event) {
  const current = event.target.closest('[role="tab"]');
  if (!current) return;
  const i = TABS.indexOf(current.dataset.tab);
  const moves = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 };
  if (!(event.key in moves)) return;
  event.preventDefault();
  showTab(TABS[(moves[event.key] + TABS.length) % TABS.length], { focus: true });
}

/** Deep links: #new #ask #inbox #inventory. */
function tabFromHash() {
  const name = location.hash.replace("#", "");
  return TABS.includes(name) ? name : null;
}

// ------------------------------------------------------------------ 1 Speak → 2 Check → 3 Send

/** Fields the broker still has to look at (yellow = ask, red = unknown area). */
function pendingChecks(r) {
  return (r && r.fields ? r.fields : []).filter((f) => f.status === "yellow" || f.status === "red").length;
}

/** Light up the current step. `activity` = "listening" | "working" while that is happening. */
function updateSteps(activity) {
  const r = state.result;
  const drawn = Boolean($("#result-card [data-story]"));
  const todo = drawn && r && r.kind === "listing" ? pendingChecks(r) : 0;
  let now = 1;
  if (!activity && drawn && r && r.kind === "listing") now = state.sent ? 4 : (todo ? 2 : 3);
  const notes = {
    1: activity === "listening" ? "Listening… tap to stop" : (activity === "working" ? "Reading it…" : "Mic, sample or type"),
    2: now >= 2 ? (todo ? `${todo} thing${todo === 1 ? "" : "s"} to check` : "All good") : "Fix anything yellow",
    3: now === 4 ? "Sent ✓" : (now === 3 ? "Ready — pick a client" : "WhatsApp in one tap"),
  };
  document.querySelectorAll("#steps [data-step]").forEach((li) => {
    const n = Number(li.dataset.step);
    li.classList.toggle("is-done", n < now);
    li.classList.toggle("is-now", n === now);
    if (n === now) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    const note = li.querySelector("[data-step-note]");
    if (note) note.textContent = notes[n];
  });
}

/** Tapping a step jumps to its part of the New listing tab. */
function gotoStep(n) {
  showTab("new");
  const target = { 1: "#input-card", 2: "#sec-listing", 3: "#sec-send" }[n];
  const el = $(target) || $("#story");
  scrollToEl(el, n === 1 ? "start" : "start");
  if (n === 1 && window.matchMedia("(min-width: 1024px)").matches) scrollToEl($("#app"));
}

// ------------------------------------------------------------------ first-visit coach marks

const COACH_STEPS = [
  { title: "Speak here", text: "Tap the big mic and say the flat the way you'd tell another broker — Telugu-English or English. No mic? Tap a sample.", target: () => $("#mic-wrap") },
  { title: "Check here", text: "Cheeti fills the listing. Green is heard, yellow needs you: say or type the fix. Grey means not said.", target: () => $("#story") },
  { title: "Send here", text: "Clients who fit appear with reasons. One tap sends the WhatsApp — the phone number is never shared.", target: () => $("#sec-send") || $("#ghost-send") || $("#story") },
];
const coach = { index: -1, raf: 0 };

function storageGet(key) {
  try { return window.localStorage.getItem(key); } catch (_) { return null; }
}

function storageSet(key, value) {
  try { window.localStorage.setItem(key, value); } catch (_) { /* private mode */ }
}

function startCoach() {
  showTab("new");
  coach.index = 0;
  $("#coach").hidden = false;
  showCoachStep();
}

function showCoachStep() {
  const step = COACH_STEPS[coach.index];
  if (!step) { endCoach(); return; }
  $("#coach-count").textContent = `${coach.index + 1} of ${COACH_STEPS.length}`;
  $("#coach-title").textContent = step.title;
  $("#coach-text").textContent = step.text;
  $("#coach-next").textContent = coach.index === COACH_STEPS.length - 1 ? "Got it" : "Next";
  const el = step.target();
  if (el) {
    const r = el.getBoundingClientRect();
    if (r.top < 70 || r.bottom > window.innerHeight - 80) el.scrollIntoView({ block: "center", behavior: "auto" });
  }
  placeCoach();
  $("#coach-next").focus({ preventScroll: true });
}

/** Spotlight + card follow the target (on scroll/resize). Transform only: no layout shift. */
function placeCoach() {
  if (coach.index < 0) return;
  const el = COACH_STEPS[coach.index].target();
  const spot = $("#coach .coach-spot");
  const card = $("#coach .coach-card");
  if (!el) return;
  const r = el.getBoundingClientRect();
  const pad = 10;
  const w = Math.min(r.width + pad * 2, window.innerWidth - 8);
  const h = Math.min(r.height + pad * 2, window.innerHeight - 8);
  spot.style.width = `${w}px`;
  spot.style.height = `${h}px`;
  spot.style.transform = `translate(${Math.max(4, r.left - pad)}px, ${Math.max(4, r.top - pad)}px)`;
  const cw = card.offsetWidth;
  const ch = card.offsetHeight;
  const gap = pad + 14;
  let left;
  let top;
  if (r.right + gap + cw < window.innerWidth - 16) {            // room on the right (desktop)
    left = r.right + gap;
    top = r.top + Math.min(r.height, 240) / 2 - ch / 2;
  } else if (r.left - gap - cw > 16) {                          // room on the left
    left = r.left - gap - cw;
    top = r.top + Math.min(r.height, 240) / 2 - ch / 2;
  } else {                                                      // phone: below, else above
    left = Math.min(Math.max(16, r.left), window.innerWidth - cw - 16);
    const below = r.bottom + gap;
    top = below + ch < window.innerHeight - 16 ? below : r.top - gap - ch;
  }
  top = Math.min(Math.max(top, 72), window.innerHeight - ch - 16);
  card.style.transform = `translate(${left}px, ${top}px)`;
}

function nextCoach() {
  coach.index += 1;
  if (coach.index >= COACH_STEPS.length) endCoach(); else showCoachStep();
}

function endCoach() {
  coach.index = -1;
  $("#coach").hidden = true;
  storageSet(COACH_KEY, "done");
  $("#help-btn").focus({ preventScroll: true });
}

/** First visit only: show the tips once the workspace is on screen. */
function initCoach() {
  const onMove = () => {
    if (coach.index < 0 || coach.raf) return;
    coach.raf = requestAnimationFrame(() => { coach.raf = 0; placeCoach(); });
  };
  window.addEventListener("scroll", onMove, { passive: true });
  window.addEventListener("resize", onMove);
  if (storageGet(COACH_KEY) || !("IntersectionObserver" in window)) return;
  const io = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    io.disconnect();
    if (coach.index < 0 && !storageGet(COACH_KEY) && state.tab === "new") setTimeout(startCoach, 400);
  }, { threshold: 0.35 });
  io.observe($("#panel-new"));
}

// ------------------------------------------------------------------ boot

function sampleChip(s) {
  const tag = { en: "EN", "hi-en": "HI-EN" }[s.language] || "TE-EN";
  const play = s.audio_url ? icon("speaker", "w-3.5 h-3.5 flex-none opacity-70") : "";
  const label = s.title;
  const title = s.audio_url ? `${s.title} · plays the recording` : s.title;
  return `<button type="button" class="sample-chip" data-action="sample" data-id="${esc(s.id)}" title="${esc(title)}">
            <span class="tag">${tag}</span><span>${esc(label)}</span>${play}
          </button>`;
}

/** Listing samples under the big mic; the client-requirement sample in "Find for a client". */
function renderSamples() {
  const box = $("#samples");
  const askBox = $("#ask-samples");
  if (!state.samples.length) {
    box.innerHTML = '<p class="text-sm text-slate-500">Samples unavailable right now.</p>';
    askBox.innerHTML = "";
    return;
  }
  box.innerHTML = state.samples.filter((s) => s.kind !== "requirement").map(sampleChip).join("");
  askBox.innerHTML = state.samples.filter((s) => s.kind === "requirement").map(sampleChip).join("")
    || '<p class="text-sm text-slate-500">No client sample right now.</p>';
}

async function loadHealth() {
  const res = await api("/api/health");
  if (!res.ok) return;
  state.health = res.data;
  const demo = res.data.demo_mode;
  $("#mode-badge-text").textContent = demo ? DEMO_BADGE : LIVE_BADGE;
  $("#mode-badge").title = demo ? DEMO_HINT : LIVE_HINT;
  if (demo) {
    $("#voice-hint").textContent = Recognition ? DEMO_HINT : NO_VOICE;
  } else {
    $("#voice-hint").textContent = canRecord() || Recognition ? LIVE_HINT : LIVE_ERRORS.unsupported;
  }
  const upload = $("#upload-wrap");
  if (upload) upload.hidden = !live();
}

async function loadSamples() {
  const res = await api("/api/samples?all=1");
  state.samples = res.ok ? res.data : [];
  renderSamples();
}

function onClick(event) {
  const tabButton = event.target.closest('[role="tab"]');
  if (tabButton) { showTab(tabButton.dataset.tab); return; }
  const el = event.target.closest("[data-action], [data-toast]");
  if (!el) return;
  const action = el.dataset.action;
  if (el.hasAttribute("data-sent") && el.closest("#matches-card")) { state.sent = true; updateSteps(); }
  if (el.dataset.toast) toast(el.dataset.toast);
  if (!action) return;
  if (action === "sample") runSample(el.dataset.id);
  else if (action === "mic") { showTab("new"); listen("main"); }
  else if (action === "ask-mic") listen("ask");
  else if (action === "update-mic") listen("update");
  else if (action === "goto-tab") { event.preventDefault(); gotoTab(el.dataset.tab); }
  else if (action === "goto-step") gotoStep(Number(el.dataset.step));
  else if (action === "coach") startCoach();
  else if (action === "coach-next") nextCoach();
  else if (action === "coach-skip") endCoach();
  else if (action === "focus-type") { scrollToEl($("#text-form"), "center"); $("#text-input").focus({ preventScroll: true }); }
  else if (action === "inv-status") runCommand(`${el.dataset.id} ${el.dataset.cmd}`);
  else if (action === "update-example") { $("#update-input").value = "Kondapur 2BHK rented out"; $("#update-input").focus(); }
  else if (action === "say-fix") listen("fix");
  else if (action === "hear") hear(state.result, "hear");
  else if (action === "add-area") addArea(el.dataset.name);
  else if (action === "ask-hear") hear(state.ask, "ask-hear");
  else if (action === "copy") copyText((state.result && state.result.share && state.result.share.text) || "");
  else if (action === "ask-copy") copyText((state.ask && state.ask.share && state.ask.share.text) || "");
  else if (action === "retry") { if (state.lastAction) state.lastAction(); }
  else if (action === "ask-retry") { if (state.askRetry) state.askRetry(); else clearAsk(); }
  else if (action === "ask-close") clearAsk();
  else if (action === "edit") { state.editing = el.dataset.field; renderResult(state.result, { chitOnly: true }); }
  else if (action === "cancel-edit") { state.editing = null; renderResult(state.result, { chitOnly: true }); }
  else if (action === "close-result" || action === "new-listing") {
    clearResults();
  } else if (action === "hero-mic") {
    heroMic();
  } else if (action === "hero-sample") {
    heroSample();
  } else if (action === "open-note") {
    openNote(Number(el.dataset.index));
  } else if (action === "brief") {
    playBrief();
  } else if (action === "update-pick") {
    runCommand(`${el.dataset.id} ${state.lastCommand}`);
  } else if (action === "update-hear") {
    const say = (state.update && state.update.say) || {};
    sayAloud(say.te, say.en, "update-hear", "Hear it");
  } else if (action === "update-retry") {
    if (state.updateRetry) state.updateRetry(); else closeUpdate();
  } else if (action === "update-close") {
    closeUpdate();
  } else if (action === "inbox-sample") {
    runInboxSample();
  } else if (action === "inbox-retry") {
    if (state.inboxRetry) state.inboxRetry(); else closeInbox();
  } else if (action === "inbox-close") {
    closeInbox();
  } else if (action === "inbox-open") {
    openInboxListing(el.dataset.id);
  } else if (action === "inbox-ask") {
    openInboxRequirement(Number(el.dataset.index));
  } else if (action === "share-card") {
    shareCard(el.dataset.id);
  } else if (action === "fix-text-retry") {
    const form = $("#fix-text-form");
    if (form) form.requestSubmit();
  }
}

function onSubmit(event) {
  const form = event.target;
  if (form.id === "text-form") {
    event.preventDefault();
    const text = $("#text-input").value.trim();
    if (!text) { toast("Type what the broker said first"); return; }
    runText(text, "listing", "typed note");
  } else if (form.id === "update-form") {
    event.preventDefault();
    const text = $("#update-input").value.trim();
    if (!text) { toast("Type an update first, e.g. Kondapur 2BHK rented out"); return; }
    runCommand(text);
  } else if (form.id === "ask-form") {
    event.preventDefault();
    const text = $("#ask-input").value.trim();
    if (!text) { toast("Type what the client needs first"); return; }
    runText(text, "requirement");
  } else if (form.id === "fix-text-form") {
    event.preventDefault();
    const text = $("#fix-text").value.trim();
    if (text) amend(text, "fix-text-retry");
  } else if (form.classList.contains("fix-form")) {
    event.preventDefault();
    const value = form.elements.value.value.trim();
    if (!value) { toast("Type or pick a value first"); return; }
    fix(form.dataset.field, value);
  }
}

function onChange(event) {
  const el = event.target;
  if (el.matches("select[data-fix]") && el.value) fix(el.dataset.fix, el.value);
  if (el.id === "notes-input") {
    uploadNotes(el.files);
    el.value = "";   // the same files can be picked again
  }
  if (el.id === "inbox-input") {
    importChat(el.files && el.files[0]);
    el.value = "";
  }
}

function onKey(event) {
  if (event.target.closest && event.target.closest('[role="tab"]')) onTabKey(event);
  if (event.key === "Escape" && coach.index >= 0) { endCoach(); return; }
  if (event.key === "Escape" && state.editing) {
    state.editing = null;
    renderResult(state.result, { chitOnly: true });
  }
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && event.target.matches("textarea")) {
    event.target.form.requestSubmit();
  }
}

// ---------------------------------------------------------------- "How it works" wheel (scrolling turns it)

const WHEEL_SEG_VH = 62;     // page scroll per step, in % of the screen height
const WHEEL_HOLD = 0.2;      // share of each step where the wheel rests on a card
const WHEEL_EASE = 0.14;     // how fast the wheel catches up with the scroll (0..1 per frame)

/** Scroll-driven wheel: the stage sticks while the page scrolls past and the posters ride a big rim.
 *  The centre card is full size; the others shrink, tilt and fade. Reduced motion keeps the plain grid. */
function initWheel() {
  const wheel = document.querySelector("[data-wheel]");
  if (!wheel || reducedMotion()) return;
  try { startWheel(wheel); } catch (err) {
    console.warn("[cheeti] wheel off:", err);
    wheel.classList.remove("wheel-js");
    wheel.style.height = "";
  }
}

/** Switch the section into wheel mode and wire scroll, resize, dots, arrows, keys, swipe and card clicks. */
function startWheel(wheel) {
  const ring = wheel.querySelector(".wheel-ring");
  const cards = Array.from(ring.querySelectorAll(".wheel-card"));
  const w = {
    wheel, ring, cards, n: cards.length, cur: 0, target: 0, raf: 0, shown: -1, geo: null, stops: [],
    stage: wheel.querySelector(".wheel-stage"),
    rim: ring.querySelector(".wheel-rim"),
    dots: Array.from(wheel.querySelectorAll(".crsl-dot")),
    names: cards.map((card) => card.querySelector("h3").textContent),
  };
  wheel.classList.add("wheel-js");
  const section = wheel.closest("section");
  if (section) section.classList.add("how-wheel");
  wheel.style.height = `calc(100vh + ${(w.n - 1) * WHEEL_SEG_VH}vh)`;
  layoutWheel(w);
  w.cur = w.target = wheelTarget(w);
  paintWheel(w);

  const kick = () => {
    w.target = wheelTarget(w);
    if (!w.raf) w.raf = requestAnimationFrame(() => tickWheel(w));
  };
  window.addEventListener("scroll", kick, { passive: true });
  window.addEventListener("resize", () => { layoutWheel(w); paintWheel(w); kick(); });
  w.dots.forEach((dot, i) => dot.addEventListener("click", () => wheelGo(w, i)));
  const prev = wheel.querySelector(".crsl-prev");
  const next = wheel.querySelector(".crsl-next");
  if (prev) prev.addEventListener("click", () => wheelStep(w, -1));
  if (next) next.addEventListener("click", () => wheelStep(w, 1));
  cards.forEach((card, i) => card.addEventListener("click", () => { if (i !== wheelIndex(w)) wheelGo(w, i); }));
  w.stage.addEventListener("keydown", (event) => wheelKey(w, event));
  wheelSwipe(w);
}

/** Card size, rim radius and the angle between cards, from the space the stage has. */
function layoutWheel(w) {
  const vw = document.documentElement.clientWidth;
  const cardH = Math.round(Math.max(236, Math.min(360, w.ring.clientHeight * 0.9)));
  const cardW = Math.round(Math.min(400, vw * 0.74, cardH * 1.2));
  const radius = cardW * 2.7;                       // pivot -> card centre
  const cord = radius + cardH / 2;                  // pivot -> the cord the cards hang from
  const step = Math.asin(Math.min(0.95, (cardW * 0.97) / cord));   // neighbours almost touch: one connected band
  w.geo = { cardW, cardH, radius, cord, step };
  w.ring.style.setProperty("--card-w", `${cardW}px`);
  w.ring.style.setProperty("--card-h", `${cardH}px`);
  drawRim(w);
}

/** The wheel itself: the cord the cards hang from, a ticked inner dial, spokes and one stop per card. */
function drawRim(w) {
  const { radius: R, cardH, cord, step } = w.geo;
  const inner = Math.max(40, R - cardH / 2 - 34);
  const at = (angle, r) => [R + r * Math.sin(angle), R - r * Math.cos(angle)].map((v) => v.toFixed(1));
  let spokes = "";
  const count = Math.floor((2 * Math.PI) / step);
  for (let k = 0; k < count; k++) {
    const [x, y] = at(k * step, inner);
    spokes += `<line class="spoke${k < w.n ? " main" : ""}" x1="${R}" y1="${R}" x2="${x}" y2="${y}"/>`;
  }
  let stops = "";
  for (let i = 0; i < w.n; i++) {
    const [x, y] = at(i * step, inner + 6);
    stops += `<circle class="stop" cx="${x}" cy="${y}" r="7"/>`;
  }
  const size = 2 * R;
  w.rim.setAttribute("viewBox", `0 0 ${size} ${size}`);
  w.rim.style.width = `${size}px`;
  w.rim.style.height = `${size}px`;
  w.rim.style.marginLeft = `${-R}px`;
  w.rim.innerHTML = `<circle class="cord" cx="${R}" cy="${R}" r="${cord}"/>${spokes}`
    + `<circle class="ticks" cx="${R}" cy="${R}" r="${inner}" pathLength="720"/>`
    + `<circle class="rim" cx="${R}" cy="${R}" r="${inner + 12}"/>${stops}`;
  w.stops = Array.from(w.rim.querySelectorAll(".stop"));
  w.shown = -1;
}

/** Scroll position -> wheel position (0 .. n-1), resting on each card for a moment. */
function wheelTarget(w) {
  const room = Math.max(1, w.wheel.offsetHeight - w.stage.offsetHeight);
  const done = Math.max(0, Math.min(1, -w.wheel.getBoundingClientRect().top / room));
  const raw = done * (w.n - 1);
  const i = Math.min(Math.floor(raw), w.n - 2);
  const t = raw - i;
  if (t <= WHEEL_HOLD) return i;
  if (t >= 1 - WHEEL_HOLD) return i + 1;
  const x = (t - WHEEL_HOLD) / (1 - 2 * WHEEL_HOLD);
  return i + x * x * (3 - 2 * x);
}

/** One animation frame: ease the wheel towards where the scroll says it should be. */
function tickWheel(w) {
  w.raf = 0;
  const diff = w.target - w.cur;
  w.cur = Math.abs(diff) < 0.001 ? w.target : w.cur + diff * WHEEL_EASE;
  paintWheel(w);
  if (w.cur !== w.target) w.raf = requestAnimationFrame(() => tickWheel(w));
}

/** Hang every card from the cord by its top edge: centre card full size, the others smaller and fainter. */
function paintWheel(w) {
  const { cord, step } = w.geo;
  const deg = 180 / Math.PI;
  w.cards.forEach((card, i) => {
    const d = i - w.cur;
    const far = Math.abs(d);
    const angle = d * step;
    const x = cord * Math.sin(angle);               // top-centre of the card rides the cord
    const y = cord * (1 - Math.cos(angle));
    const scale = 1 - 0.14 * Math.min(far, 3);
    const fade = far <= 1 ? 1 - 0.08 * far : Math.max(0, 0.92 - 0.38 * (far - 1));
    card.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) rotate(${(angle * deg).toFixed(2)}deg) scale(${scale.toFixed(3)})`;
    card.style.opacity = fade.toFixed(3);
    card.style.visibility = fade < 0.02 ? "hidden" : "visible";
    card.style.zIndex = String(100 - Math.round(far * 10));
  });
  w.rim.style.transform = `rotate(${(-w.cur * step * deg).toFixed(2)}deg)`;
  const now = Math.round(w.cur);
  if (now !== w.shown) markWheel(w, now);
}

/** Dots, rim stops, the "03 / 06" caption and the centre-card glow follow the card nearest the top. */
function markWheel(w, now) {
  w.shown = now;
  w.cards.forEach((card, i) => card.classList.toggle("is-center", i === now));
  w.stops.forEach((stop, i) => stop.classList.toggle("is-on", i === now));
  w.dots.forEach((dot, i) => {
    if (i === now) dot.setAttribute("aria-current", "true");
    else dot.removeAttribute("aria-current");
  });
  const num = $("#wheel-now");
  const name = $("#wheel-name");
  if (num) num.textContent = String(now + 1).padStart(2, "0");
  if (name) name.textContent = w.names[now] || "";
}

/** The card the wheel is heading to (so quick key presses add up). */
function wheelIndex(w) {
  return Math.round(w.target);
}

/** Turn to card `index` by moving the page; the sticky stage stays put, so only the wheel visibly spins. */
function wheelGo(w, index) {
  const i = Math.max(0, Math.min(w.n - 1, index));
  const room = Math.max(1, w.wheel.offsetHeight - w.stage.offsetHeight);
  const top = window.scrollY + w.wheel.getBoundingClientRect().top + (i / (w.n - 1)) * room;
  window.scrollTo(0, Math.round(top));
  w.target = i;
  if (!w.raf) w.raf = requestAnimationFrame(() => tickWheel(w));
}

/** Arrow buttons: one card on, wrapping round at either end. */
function wheelStep(w, dir) {
  const i = wheelIndex(w) + dir;
  wheelGo(w, i < 0 ? w.n - 1 : i >= w.n ? 0 : i);
}

/** Left / Right / Home / End while the wheel has focus. */
function wheelKey(w, event) {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  const i = wheelIndex(w);
  const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: w.n - 1 }[event.key];
  if (to === undefined) return;
  event.preventDefault();
  wheelGo(w, to);
}

/** A sideways swipe on the stage turns the wheel one card (vertical swipes just scroll the page). */
function wheelSwipe(w) {
  let x0 = 0;
  let y0 = 0;
  w.stage.addEventListener("touchstart", (event) => {
    x0 = event.touches[0].clientX;
    y0 = event.touches[0].clientY;
  }, { passive: true });
  w.stage.addEventListener("touchend", (event) => {
    const touch = event.changedTouches[0];
    const dx = touch.clientX - x0;
    const dy = touch.clientY - y0;
    if (Math.abs(dx) > 48 && Math.abs(dx) > 1.5 * Math.abs(dy)) wheelGo(w, wheelIndex(w) + (dx < 0 ? 1 : -1));
  }, { passive: true });
}

// ------------------------------------------------------------------ footer word: "Cheeti" across languages

const FOOT_WORDS = [
  { lang: "te", text: "చీటీ", name: "Telugu" },
  { lang: "hi", text: "चिट्ठी", name: "Hindi" },
  { lang: "ta", text: "சீட்டு", name: "Tamil" },
  { lang: "kn", text: "ಚೀಟಿ", name: "Kannada" },
  { lang: "ml", text: "ചീട്ട്", name: "Malayalam" },
  { lang: "bn", text: "চিঠি", name: "Bengali" },
  { lang: "en", text: "Cheeti", name: "English" },
];
const FOOT_HOLD_MS = 3000;      // how long each word rests
const FOOT_MORPH_MS = 2000;     // dissolve -> swirl -> reassemble
const FOOT_FADE_MS = 320;       // text <-> particles crossfade

/** Shrink the footer word only if it would overflow its column; keep the block height fixed. */
function fitFootWord(el) {
  el.style.fontSize = "";
  const room = el.parentElement.clientWidth;
  if (el.offsetWidth > room) {
    const size = parseFloat(getComputedStyle(el).fontSize);
    el.style.fontSize = `${Math.floor(size * (room / el.offsetWidth) * 0.98)}px`;
  }
}

/** Points covering the footer word's glyphs, in canvas CSS pixels, sorted left to right. */
function sampleFootWord(el, box) {
  const span = el.querySelector(".foot-outline");
  const cs = getComputedStyle(el);
  const size = parseFloat(cs.fontSize);
  const r = span.getBoundingClientRect();
  const off = document.createElement("canvas");
  off.width = Math.ceil(box.width);
  off.height = Math.ceil(box.height);
  const ctx = off.getContext("2d", { willReadFrequently: true });
  ctx.font = `${cs.fontWeight} ${size}px ${cs.fontFamily}`;
  if ("letterSpacing" in ctx && cs.letterSpacing !== "normal") ctx.letterSpacing = cs.letterSpacing;
  const m = ctx.measureText(span.textContent);
  const ascent = m.fontBoundingBoxAscent ?? size * 0.8;
  const descent = m.fontBoundingBoxDescent ?? size * 0.2;
  // CSS centres the font's ascent+descent inside the span's content box: find the baseline the same way.
  const baseline = r.top - box.top + (r.height - ascent - descent) / 2 + ascent;
  ctx.fillStyle = "#000";
  ctx.fillText(span.textContent, r.left - box.left, baseline);
  const gap = Math.max(3, Math.round(size / 48));
  const data = ctx.getImageData(0, 0, off.width, off.height).data;
  const pts = [];
  for (let y = 0; y < off.height; y += gap) {
    for (let x = 0; x < off.width; x += gap) {
      if (data[(y * off.width + x) * 4 + 3] > 140) pts.push({ x, y });
    }
  }
  pts.sort((a, b) => a.x - b.x || a.y - b.y);
  return { pts, gap, size };
}

const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);

/** Cycle the big footer word through Indian languages; each change dissolves into particles that
 *  swirl and settle into the next word (still Telugu only when motion is reduced). */
function initFootWord() {
  const el = $("#foot-word");
  if (!el || reducedMotion()) return;
  const spans = [el.querySelector(".foot-outline"), el.querySelector(".foot-fill")];
  const canvas = document.createElement("canvas");
  canvas.className = "foot-dust";
  canvas.setAttribute("aria-hidden", "true");
  el.parentElement.appendChild(canvas);
  const ctx = canvas.getContext("2d");

  const lockHeight = () => { el.style.minHeight = ""; el.style.fontSize = ""; el.style.minHeight = `${el.offsetHeight}px`; fitFootWord(el); };
  lockHeight();
  if (document.fonts) {
    document.fonts.ready.then(lockHeight);
    FOOT_WORDS.forEach((w) => {   // fetch every script's font now so each morph samples the real glyphs
      el.lang = w.lang;
      document.fonts.load(`800 100px ${getComputedStyle(el).fontFamily}`, w.text).catch(() => {});
    });
    el.lang = FOOT_WORDS[0].lang;
  }
  let resizeTimer = 0;
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(lockHeight, 150); });

  /** Size the particle canvas over the word with room for the swirl; returns its box. */
  const placeCanvas = () => {
    const pad = parseFloat(getComputedStyle(el).fontSize) * 0.35;
    canvas.style.top = `${el.offsetTop - pad}px`;
    canvas.style.height = `${el.offsetHeight + pad * 2}px`;
    canvas.classList.add("on");
    const box = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(box.width * dpr);
    canvas.height = Math.round(box.height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return box;
  };

  const show = (w) => {
    el.lang = w.lang;
    el.setAttribute("aria-label", `Cheeti in ${w.name}`);
    spans.forEach((s) => { s.textContent = w.text; });
    fitFootWord(el);
  };

  /** Pair every old point with a new one and give it a curved path through a scattered midpoint. */
  const buildParticles = (from, to, box) => {
    const n = Math.max(from.pts.length, to.pts.length);
    if (!from.pts.length || !to.pts.length) return [];
    const cx = box.width / 2;
    const cy = box.height / 2;
    const spread = Math.max(from.size, to.size) * 0.55;
    const parts = [];
    for (let k = 0; k < n; k++) {
      const a = from.pts[Math.floor((k * from.pts.length) / n)];
      const b = to.pts[Math.floor((k * to.pts.length) / n)];
      const ang = Math.atan2(a.y - cy, a.x - cx) + (Math.random() - 0.5) * 1.6;
      const dist = spread * (0.35 + Math.random() * 0.75);
      parts.push({
        ax: a.x, ay: a.y, bx: b.x, by: b.y,
        cx: (a.x + b.x) / 2 + Math.cos(ang) * dist,
        cy: (a.y + b.y) / 2 + Math.sin(ang) * dist - spread * 0.25,
        delay: (a.x / box.width) * 0.28 + Math.random() * 0.06,   // a wave that runs left to right
        spark: Math.random() < 0.14,
        twinkle: Math.random() * Math.PI * 2,
      });
    }
    return parts;
  };

  /** Run one morph; resolves when the new word is back as real text. */
  const morph = (next) => new Promise((done) => {
    const box = placeCanvas();
    const from = sampleFootWord(el, box);
    show(next);
    const to = sampleFootWord(el, box);
    const parts = buildParticles(from, to, box);
    if (!parts.length) { canvas.classList.remove("on"); done(); return; }
    const dot = Math.max(from.gap, to.gap) * 0.78;
    const main = getComputedStyle(spans[1]).color;
    const spark = getComputedStyle(document.documentElement).getPropertyValue("--bone").trim() || "#fff";
    el.classList.add("morph");
    canvas.style.opacity = "1";
    const start = performance.now();
    const frame = (now) => {
      const t = Math.min(1, (now - start) / FOOT_MORPH_MS);
      const fadeIn = Math.min(1, (now - start) / FOOT_FADE_MS);
      ctx.clearRect(0, 0, box.width, box.height);
      for (const p of parts) {
        const local = Math.min(1, Math.max(0, (t - p.delay) / 0.66));
        const e = easeInOut(local);
        const u = 1 - e;
        const x = u * u * p.ax + 2 * u * e * p.cx + e * e * p.bx;
        const y = u * u * p.ay + 2 * u * e * p.cy + e * e * p.by;
        const flight = Math.sin(Math.PI * local);              // 0 at rest, 1 mid-air
        const s = dot * (1 - flight * 0.45);
        ctx.globalAlpha = fadeIn * Math.min(1, 0.55 + 0.45 * (1 - flight) + 0.25 * flight * Math.sin(now / 90 + p.twinkle));
        ctx.fillStyle = p.spark && flight > 0.15 ? spark : main;
        ctx.fillRect(x - s / 2, y - s / 2, s, s);
      }
      ctx.globalAlpha = 1;
      if (t < 1) { requestAnimationFrame(frame); return; }
      el.classList.remove("morph");                            // real text fades back over the settled dust
      canvas.style.opacity = "0";
      setTimeout(() => { ctx.clearRect(0, 0, box.width, box.height); canvas.classList.remove("on"); done(); }, FOOT_FADE_MS);
    };
    requestAnimationFrame(frame);
  });

  let i = 0;
  let visible = false;
  let timer = 0;
  const resume = () => { if (!timer && visible && !document.hidden) timer = setTimeout(tick, FOOT_HOLD_MS); };
  const tick = async () => {
    timer = 0;
    if (!visible || document.hidden) return;
    timer = -1;   // busy: a resume during the morph must not start a second cycle
    i = (i + 1) % FOOT_WORDS.length;
    try {
      await morph(FOOT_WORDS[i]);
    } catch (err) {                                            // canvas trouble: fall back to a plain swap
      console.warn("footer morph", err);
      el.classList.remove("morph");
      canvas.style.opacity = "0";
      canvas.classList.remove("on");
      show(FOOT_WORDS[i]);
    }
    timer = 0;
    resume();
  };
  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; resume(); }).observe(el.closest("footer") || el);
  document.addEventListener("visibilitychange", resume);
}

function boot() {
  $("#result-card").innerHTML = emptyChit();
  showTail(false);
  $("#ask-results").innerHTML = askEmpty();
  $("#inbox-results").innerHTML = inboxEmpty();
  document.addEventListener("click", onClick);
  document.addEventListener("submit", onSubmit);
  document.addEventListener("change", onChange);
  document.addEventListener("keydown", onKey);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && session) stopListening(session);
    if (document.hidden && recording) stopRecording(recording);
  });
  window.addEventListener("hashchange", () => { const t = tabFromHash(); if (t) gotoTab(t); });
  if ("speechSynthesis" in window) window.speechSynthesis.getVoices();
  const linked = tabFromHash();
  showTab(linked || "new", { hash: false });
  if (linked) requestAnimationFrame(() => $("#app").scrollIntoView({ block: "start" }));
  updateSteps();
  initBottomBar();
  initCoach();
  initWheel();
  initFootWord();
  loadHealth();
  loadSamples();
  loadLists();
}

document.addEventListener("DOMContentLoaded", boot);

// Cheeti front end: vanilla JS, no build step.
// A voice note (or typed text) turns into a verified "chit", matched to clients.
"use strict";

// ------------------------------------------------------------------ constants

const DEMO_BADGE = "Demo · browser voice";
const LIVE_BADGE = "Live · Sarvam voice";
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
const AVATAR_COLOURS = ["#3730A3", "#6D28D9", "#0369A1", "#334155", "#A21CAF", "#1E1B4B", "#4F46E5", "#0E7490"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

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
  mode: "listing",          // "listing" | "requirement"
  result: null,             // last RESULT
  via: "voice note",        // how the current chit was made
  editing: null,            // field being edited inline
  lastAction: null,         // for Retry
  localities: [],           // names, learned from red chips
  samples: [],
  busy: false,
  epoch: 0,                 // bumps when results are closed; late responses are ignored
  matchesHidden: false,
  batch: null,              // several uploaded voice notes: one RESULT (or {error}) each
  batchIndex: 0,
  hearing: false,           // Sarvam read-back is loading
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

function toast(message) {
  const box = $("#toasts");
  const el = document.createElement("div");
  el.className = "toast pointer-events-auto rounded-xl bg-ink text-white text-sm font-medium px-4 py-2.5 shadow-lg";
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 250); }, 2200);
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

const CHIT_DRAWING = `
  <svg viewBox="0 0 160 110" class="w-40 h-28 mx-auto text-slate-300" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
    <path d="M22 14h116v82a6 6 0 0 1-6 6H28a6 6 0 0 1-6-6z"/>
    <path d="M22 14c5 0 5 4 10 4s5-4 10-4 5 4 10 4 5-4 10-4 5 4 10 4 5-4 10-4 5 4 10 4 5-4 10-4 5 4 10 4 5-4 10-4 4 4 8 4"/>
    <path d="M36 38h56M36 54h88M36 68h70M36 82h40"/><path d="M28 30v62" stroke="#A5B4FC"/>
  </svg>`;

function emptyChit() {
  return `
    <div class="card p-8 text-center">
      ${CHIT_DRAWING}
      <p class="mt-3 text-slate-600">Speak a flat and it becomes a verified chit.</p>
      <button type="button" class="btn-outline mt-4" data-action="sample" data-id="s1">Try a sample</button>
    </div>`;
}

function emptyMatches(text = "Matching clients appear here.") {
  return `
    <h2 class="font-display text-xl">Matches</h2>
    <div class="py-8 text-center">
      ${CHIT_DRAWING.replace("w-40 h-28", "w-24 h-16")}
      <p class="mt-2 text-sm text-slate-500">${esc(text)}</p>
      <button type="button" class="btn-outline mt-3" data-action="sample" data-id="s1">Try a sample</button>
    </div>`;
}

function chitSkeleton() {
  const chips = Array.from({ length: 8 }, () => '<div class="sk h-14"></div>').join("");
  return `
    <div class="chit" aria-busy="true" aria-label="Making your chit">
      <div class="flex justify-between gap-4"><div class="sk h-8 w-1/2"></div><div class="sk h-8 w-24"></div></div>
      <div class="sk h-4 w-3/4 mt-3"></div>
      <div class="grid grid-cols-2 gap-2 mt-5">${chips}</div>
      <div class="sk h-12 w-full mt-5"></div>
    </div>`;
}

function matchesSkeleton() {
  const row = '<div class="flex gap-3 items-center py-3"><div class="sk w-11 h-11 rounded-full"></div><div class="flex-1"><div class="sk h-4 w-1/2"></div><div class="sk h-3 w-3/4 mt-2"></div></div><div class="sk w-12 h-12 rounded-full"></div></div>';
  return `<h2 class="font-display text-xl">Matches</h2>${row}${row}${row}`;
}

function errorCard(message) {
  return `
    <div class="card p-6" role="alert">
      <p class="font-display text-xl">That didn't work</p>
      <p class="mt-1 text-slate-600">${esc(message)}</p>
      <div class="mt-4 flex flex-wrap gap-2">
        <button type="button" class="btn-solid" data-action="retry">${icon("retry", "w-4 h-4")} Retry</button>
        <button type="button" class="btn-outline" data-action="sample" data-id="s1">Try a sample</button>
      </div>
    </div>`;
}

function showLoading() {
  $("#result-card").innerHTML = chitSkeleton();
  $("#matches-card").innerHTML = matchesSkeleton();
}

function showError(message) {
  $("#result-card").innerHTML = errorCard(message);
  if (!state.result) $("#matches-card").innerHTML = emptyMatches();
  else renderResult(state.result, { keepChit: true });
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
    control = `<select id="${id}" name="value" class="flex-1 min-w-0 h-11 rounded-lg border border-slate-300 bg-white px-2 text-sm"><option value="">Choose…</option>${opts}</select>`;
  } else if (field === "available_from") {
    control = `<input id="${id}" name="value" type="date" value="${esc(value || "")}" class="flex-1 min-w-0 h-11 rounded-lg border border-slate-300 bg-white px-2 text-sm">`;
  } else if (field === "locality") {
    const list = state.localities.length ? `list="loc-list"` : "";
    control = `<input id="${id}" name="value" type="text" ${list} value="${esc(value || "")}" placeholder="Area name" class="flex-1 min-w-0 h-11 rounded-lg border border-slate-300 bg-white px-2 text-sm">`;
  } else {
    const numeric = NUMBER_FIELDS.includes(field);
    const placeholder = MONEY_FIELDS.includes(field) ? "e.g. 28000 or 28k" : (numeric ? "Number" : "Type it");
    control = `<input id="${id}" name="value" type="text" ${numeric ? 'inputmode="numeric"' : ""} value="${esc(value ?? "")}" placeholder="${placeholder}" class="flex-1 min-w-0 h-11 rounded-lg border border-slate-300 bg-white px-2 text-sm">`;
  }
  return `
    <form class="fix-form mt-2 flex gap-1.5" data-field="${esc(field)}">
      <label for="${id}" class="sr-only">New value</label>
      ${control}
      <button type="submit" class="btn-solid !px-3 !min-h-[44px]">Save</button>
      ${cancel ? '<button type="button" class="btn-outline !px-3" data-action="cancel-edit" aria-label="Cancel">✕</button>' : ""}
    </form>
    ${autofocus ? '<span data-autofocus hidden></span>' : ""}`;
}

function chipHTML(result, f, i, opts) {
  const editable = result.kind === "listing";
  const changed = opts.changed || {};
  const isChanged = Object.prototype.hasOwnProperty.call(changed, f.name);
  const classes = ["chip", `st-${f.status}`];
  const delay = `--d:${i * 60}ms`;
  if (opts.fresh) classes.push(f.status === "yellow" ? "pulse-once" : "ink");
  if (isChanged) classes.push("flash");
  const wide = ["notes", "locality", "localities"].includes(f.name) || f.status === "yellow" || f.status === "red"
    || state.editing === f.name ? "col-span-2" : "";
  const shown = display(f.name, f.value);
  const old = isChanged ? `<s class="old text-xs">${esc(changed[f.name] || "not said")}</s>` : "";
  let body;

  if (editable && state.editing === f.name) {
    body = `<p class="text-sm font-semibold">${esc(shown || "")}</p>${editorHTML(f.name, f.value, { autofocus: true })}`;
  } else if (f.status === "yellow") {
    const q = splitQuestion(checkQuestion(result, f.name) || f.question);
    body = `
      ${shown ? `<p class="text-sm font-semibold">${esc(shown)}${old}</p>` : ""}
      <p class="q-te text-sm font-semibold mt-0.5">${esc(q.te || q.en)}</p>
      ${q.te ? `<p class="text-xs text-slate-600">${esc(q.en)}</p>` : ""}
      ${editable ? editorHTML(f.name, f.value, { cancel: false }) : ""}`;
  } else if (f.status === "red") {
    const options = (f.options || state.localities).map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join("");
    const q = splitQuestion(f.question);
    body = `
      <p class="text-sm font-semibold text-[#991B1B]">${esc(q.en)}</p>
      <p class="text-xs text-slate-600">${esc(q.te)}</p>
      ${editable ? `<label class="sr-only" for="loc-pick-${i}">Pick the area</label>
        <select id="loc-pick-${i}" data-fix="${esc(f.name)}" class="mt-2 w-full h-11 rounded-lg border border-[#DC2626] bg-white px-2 text-sm">
          <option value="">Pick the area…</option>${options}</select>` : ""}`;
  } else if (f.status === "grey") {
    body = editable
      ? `<button type="button" class="tap w-full text-left text-sm text-slate-500" data-action="edit" data-field="${esc(f.name)}" aria-label="Add ${esc(f.label)}">not said · <span class="font-semibold text-brand">+ add</span></button>`
      : `<p class="text-sm text-slate-500">not said</p>`;
  } else {
    body = editable
      ? `<button type="button" class="w-full text-left text-sm font-semibold truncate" data-action="edit" data-field="${esc(f.name)}" aria-label="Edit ${esc(f.label)}: ${esc(shown)}">${esc(shown)}${old}</button>`
      : `<p class="text-sm font-semibold truncate">${esc(shown)}</p>`;
  }
  return `
    <div class="${classes.join(" ")} ${wide}" style="${delay}" data-chip="${esc(f.name)}">
      <div class="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
        ${icon(FIELD_ICON[f.name] || "note")}<span class="truncate">${esc(f.label)}</span>
      </div>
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
  const audio = r.audio_url
    ? `<audio controls preload="none" src="${esc(r.audio_url)}" class="w-full mt-2 h-10" aria-label="Play the voice note"></audio>` : "";
  return `
    <div class="mt-5 rounded-xl bg-paper/80 border border-slate-100 p-3">
      <div class="flex items-center justify-between gap-2">
        <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Heard</p>
        ${r.source === "sample" ? '<span class="text-[11px] rounded-full bg-white border border-slate-200 px-2 py-0.5 text-slate-500">Demo: saved transcript</span>' : ""}
      </div>
      ${audio}
      <p class="mt-1.5 text-[15px] leading-relaxed">${heardHTML(original, r.heard)}</p>
      ${sameLine ? "" : `<p class="mt-1 text-sm text-slate-500 leading-relaxed">${esc(english)}</p>`}
    </div>`;
}

function timingHTML(t) {
  const chips = [["Speech", t.stt], ["Read", t.parse], ["Match", t.match], ["Total", t.total]];
  if (t.convert !== undefined) chips.unshift(["Audio", t.convert]);
  return `<div class="mt-3 flex flex-wrap gap-1.5" aria-label="Timings">
    ${chips.map(([k, v]) => `<span class="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-600"><span class="text-slate-400">${k}</span> ${ms(v)}</span>`).join("")}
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
    return { title: `${bhk} · ${where}`, pill: who, big, small };
  }
  const L = r.listing;
  const type = (L.property_type || "flat") === "flat" ? "Flat" : choiceLabel("property_type", L.property_type);
  const title = `${L.bhk ? `${L.bhk}BHK` : type} · ${L.locality || "Area?"}`;
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const big = amount ? (sale ? `₹${money(amount)}` : `₹${inr(amount)}`) : (sale ? "Price?" : "Rent?");
  return { title, pill: sale ? "For sale" : "For rent", big, small: !sale && amount ? "/month" : "" };
}

function chitHTML(r, opts) {
  const h = headline(r);
  const fields = r.fields || [];
  const greens = fields.filter((f) => f.status === "green").length;
  const isListing = r.kind === "listing";
  const chips = fields.map((f, i) => chipHTML(r, f, i, opts)).join("");
  const readback = r.readback ? `<p class="mt-2 text-sm italic text-slate-600">“${esc(r.readback.te)}”</p>` : "";
  const fixBox = isListing ? `
    <form id="fix-text-form" class="mt-3 flex gap-2">
      <label for="fix-text" class="sr-only">Type a fix</label>
      <input id="fix-text" type="text" class="flex-1 min-w-0 h-11 rounded-xl border border-slate-200 bg-white px-3 text-sm focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/30"
             placeholder="Type a fix, e.g. rent 27 thousand">
      <button type="submit" class="btn-outline">Fix</button>
    </form>` : "";
  const idTag = r.id ? `<span class="text-xs text-slate-400 font-medium">${esc(r.id)}</span>` : "";
  const newLabel = isListing ? "New listing" : "New search";
  return `
    <article class="chit" aria-label="${esc(h.title)}">
      <div class="flex items-center justify-between gap-2 -mt-1">
        <div class="flex items-center gap-2 min-w-0">
          <span class="rounded-full bg-ink text-white text-[11px] font-semibold uppercase tracking-wider px-2.5 py-1">${esc(h.pill)}</span>
          ${idTag}
        </div>
        <button type="button" class="tap -mr-2 rounded-full text-slate-500 hover:bg-slate-100 hover:text-ink flex items-center justify-center"
                data-action="close-result" aria-label="Close this ${isListing ? "listing" : "search"}">
          <svg viewBox="0 0 24 24" class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
        </button>
      </div>
      <div class="flex items-start justify-between gap-3 mt-1">
        <div class="min-w-0">
          <h2 class="font-display text-2xl sm:text-[1.7rem] leading-tight break-words">${esc(h.title)}</h2>
        </div>
        <div class="text-right flex-none">
          <p class="font-display text-[1.9rem] sm:text-4xl leading-none">${esc(h.big)}</p>
          ${h.small ? `<p class="text-xs text-slate-500 mt-1">${esc(h.small)}</p>` : ""}
        </div>
      </div>
      ${readback}
      <div class="grid grid-cols-2 gap-2 mt-4">${chips}</div>
      ${transcriptHTML(r)}
      ${timingHTML(r.timings_ms || {})}
      <div class="mt-5 pt-4 border-t border-dashed border-slate-200">
        <div class="flex items-center justify-between gap-3">
          <span class="stamp">✓ ${greens} field${greens === 1 ? "" : "s"} from 1 ${esc(state.via)}</span>
          <span class="text-xs text-slate-500">${ms((r.timings_ms || {}).total)}</span>
        </div>
        <div class="mt-4 flex flex-wrap gap-2">
          <button type="button" class="btn-outline" data-action="hear" aria-label="Hear the read-back">${icon("speaker", "w-4 h-4")} <span>Hear it</span></button>
          ${isListing ? `<button type="button" id="say-fix" class="btn-outline" data-action="say-fix" aria-pressed="false" aria-label="Say a fix">${icon("mic", "w-4 h-4")} <span>Say a fix</span></button>` : ""}
          <button type="button" class="btn-outline sm:ml-auto" data-action="new-listing">＋ ${newLabel}</button>
        </div>
        ${fixBox}
        <div id="chit-alert"></div>
      </div>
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

function scoreRing(score, best) {
  const r = 20;
  const c = 2 * Math.PI * r;
  const offset = c * (1 - Math.max(0, Math.min(100, score)) / 100);
  const colour = best ? "#F59E0B" : "#3730A3";
  return `
    <svg viewBox="0 0 48 48" class="w-12 h-12 flex-none" role="img" aria-label="Match score ${score} out of 100">
      <circle cx="24" cy="24" r="${r}" fill="none" stroke="#E0E7FF" stroke-width="4"/>
      <circle class="ring-fill" cx="24" cy="24" r="${r}" fill="none" stroke="${colour}" stroke-width="4" stroke-linecap="round"
              stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}" transform="rotate(-90 24 24)"/>
      <text x="24" y="28" text-anchor="middle" font-size="13" font-weight="700" fill="#1E1B4B" font-family="Inter, sans-serif">${score}</text>
    </svg>`;
}

function reasonHTML(reason) {
  const mark = reason.charAt(0);
  const text = reason.slice(1).trim();
  const style = { "✓": "text-brand", "~": "text-slate-500", "✗": "text-ink", "?": "text-slate-400" }[mark] || "text-slate-500";
  return `<li class="flex gap-1.5"><span class="${style} font-bold w-3 flex-none" aria-hidden="true">${esc(mark)}</span><span>${esc(text)}</span></li>`;
}

function matchRow(r, m, i) {
  const best = i === 0;
  const isListing = r.kind === "listing";
  const name = isListing ? m.name : m.title;
  const label = isListing ? display("name", m.name) : m.title;
  const avatar = isListing ? initials(m.name) : esc(m.listing_id);
  const sample = isListing && /\(sample\)/i.test(m.name) ? '<span class="text-xs text-slate-400"> (sample)</span>' : "";
  return `
    <li class="relative rounded-xl border ${best ? "border-saffron/60" : "border-slate-200"} bg-white p-3.5 ink" style="--d:${120 + i * 80}ms">
      ${best ? '<span class="ribbon">Best match</span>' : ""}
      <div class="flex items-center gap-3">
        <span class="w-11 h-11 rounded-full flex items-center justify-center text-white text-xs font-bold flex-none" style="background:${colourFor(name)}" aria-hidden="true">${avatar}</span>
        <div class="min-w-0 flex-1">
          <p class="font-semibold leading-tight truncate">${esc(label)}${sample}</p>
          ${isListing ? "" : `<p class="text-xs text-slate-500">${esc(m.listing_id)}</p>`}
        </div>
        ${scoreRing(m.score, best)}
      </div>
      <ul class="mt-2.5 space-y-1 text-sm text-slate-700">${(m.reasons || []).map(reasonHTML).join("")}</ul>
      <a href="${esc(m.whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline w-full mt-3" data-toast="Opening WhatsApp">
        ${icon("chat", "w-5 h-5")} Send on WhatsApp
      </a>
    </li>`;
}

function shareHTML(r) {
  const s = r.share || {};
  const what = r.kind === "listing" ? "listing" : "requirement";
  return `
    <div class="mt-5 pt-4 border-t border-slate-100">
      <p class="text-xs font-semibold uppercase tracking-wider text-slate-500">Share</p>
      <div class="mt-2 grid gap-2">
        <a href="${esc(s.whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline" data-toast="Opening WhatsApp">${icon("share", "w-4 h-4")} Share ${what}</a>
        <a href="${esc(s.group_whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline" data-toast="Opening WhatsApp">${icon("group", "w-4 h-4")} Post to broker group</a>
        <button type="button" class="btn-outline" data-action="copy">${icon("copy", "w-4 h-4")} Copy text</button>
      </div>
      <details class="mt-3">
        <summary class="tap flex items-center text-sm font-medium text-brand">Preview messages</summary>
        <pre class="mt-2 whitespace-pre-wrap break-words rounded-xl bg-paper p-3 text-sm font-sans">${esc(s.text)}</pre>
        <pre class="mt-2 whitespace-pre-wrap break-words rounded-xl bg-paper p-3 text-sm font-sans">${esc(s.group_text)}</pre>
      </details>
    </div>`;
}

function matchesHTML(r) {
  const isListing = r.kind === "listing";
  const sub = isListing ? "Clients who fit this flat" : "Flats that fit this client";
  const rows = (r.matches || []).map((m, i) => matchRow(r, m, i)).join("");
  const empty = `<div class="py-6 text-center">${CHIT_DRAWING.replace("w-40 h-28", "w-24 h-16")}
      <p class="mt-2 text-sm text-slate-500">${isListing ? "No saved client fits yet (score 50+)." : "No listing fits yet (score 50+)."}</p></div>`;
  return `
    <div class="flex items-center justify-between gap-2 -mt-1">
      <div class="min-w-0">
        <h2 class="font-display text-xl">Matches</h2>
        <p class="text-xs text-slate-500">${esc(sub)}</p>
      </div>
      <button type="button" class="tap -mr-2 rounded-full text-slate-500 hover:bg-slate-100 hover:text-ink flex items-center justify-center"
              data-action="close-matches" aria-label="Close matches">
        <svg viewBox="0 0 24 24" class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
      </button>
    </div>
    ${rows ? `<ul class="mt-4 space-y-4">${rows}</ul>` : empty}
    ${shareHTML(r)}`;
}

function hiddenMatches() {
  return `
    <h2 class="font-display text-xl">Matches</h2>
    <div class="py-6 text-center">
      <p class="text-sm text-slate-500">Matches closed. Your listing is still saved.</p>
      <button type="button" class="btn-outline mt-3" data-action="show-matches">Show matches again</button>
    </div>`;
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
  if (!opts.keepChit) $("#result-card").innerHTML = chitHTML(r, opts);
  if (!opts.chitOnly) $("#matches-card").innerHTML = state.matchesHidden ? hiddenMatches() : matchesHTML(r);
  const focusMe = $("[data-autofocus]");
  if (focusMe) {
    const input = focusMe.parentElement.querySelector("input, select");
    if (input) input.focus();
  }
  if (opts.changed) {
    setTimeout(() => document.querySelectorAll(".old").forEach((el) => { el.style.opacity = "0"; }), 1500);
    setTimeout(() => document.querySelectorAll(".old").forEach((el) => el.remove()), 1800);
  }
}

// ------------------------------------------------------------------ several voice notes

function batchItemHTML(item, i) {
  if (item.error) {
    return `
      <li class="rounded-xl border border-slate-200 bg-paper p-3" role="alert">
        <p class="text-xs text-slate-400 truncate">${esc(item.filename || `Voice note ${i + 1}`)}</p>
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
        <span class="block text-xs text-slate-400 truncate">${esc(item.id || "")}${item.filename ? ` · ${esc(item.filename)}` : ""}</span>
        <span class="block font-semibold truncate">${esc(h.title)}</span>
        <span class="block text-sm text-slate-600">${esc(h.big)}${esc(h.small)}${checks ? ` · <span class="text-[#92400E]">${checks} to check</span>` : ""}</span>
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
      <p class="px-1 text-xs font-semibold uppercase tracking-wider text-slate-500">${state.batch.length} voice notes · ${ok} chit${ok === 1 ? "" : "s"}</p>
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
  toast(`${ok} of ${list.length} voice notes turned into chits`);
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
function accept(response, { fresh = true, prev = null, savedToast = null, keepBatch = false } = {}) {
  if (!response.ok) {
    showError(response.error);
    return false;
  }
  state.editing = null;
  if (fresh && !keepBatch) clearBatch();
  const ownRecording = state.result && String(state.result.audio_url || "").startsWith("blob:");
  if (!fresh && ownRecording && response.data && !response.data.audio_url) {
    response.data.audio_url = state.result.audio_url;   // keep the broker's own recording playable
  }
  state.result = response.data;
  syncBatch(state.result);
  if (fresh) state.matchesHidden = false;
  const changed = prev ? changedFields(prev, response.data.listing) : null;
  renderResult(response.data, { fresh, changed });
  if (window.matchMedia("(max-width: 1023px)").matches && fresh) {
    $("#result-card").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  if (savedToast) toast(prev && changed && !Object.keys(changed).length ? "Nothing changed — try e.g. “rent 27 thousand”" : savedToast);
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

function runSample(id) {
  const sample = state.samples.find((s) => s.id === id);
  state.lastAction = () => runSample(id);
  return guarded(async () => {
    const epoch = state.epoch;
    state.via = "voice note";
    if (sample) setMode(sample.kind === "requirement" ? "requirement" : "listing");
    showLoading();
    const res = await api(`/api/samples/${encodeURIComponent(id)}/run`, { method: "POST" });
    if (!stale(epoch)) accept(res);
  });
}

function runText(text, kind, via = "typed note") {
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
  state.matchesHidden = false;
  $("#result-card").innerHTML = emptyChit();
  $("#matches-card").innerHTML = emptyMatches();
  $("#text-input").value = "";
  if (scroll && window.matchMedia("(max-width: 1023px)").matches) {
    $("#input-card").scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll('[data-action="mode"]').forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));
  const client = mode === "requirement";
  $("#mic-title").textContent = client ? "Speak a client's need" : "Speak a property";
  $("#bar-title").textContent = client ? "Speak a client's need" : "Speak a property";
  $("#text-submit").textContent = client ? "Find matches" : "Make the chit";
  $("#text-input").placeholder = client
    ? "Client Priya, 2BHK in Kondapur or Gachibowli, budget 30k, car parking"
    : "Kondapur lo 2BHK, rent 28 thousand, deposit 2 months, car parking, family only";
  ["#mic", "#bar-mic"].forEach((sel) => $(sel).setAttribute("aria-label", client ? "Start speaking a client requirement" : "Start speaking a property"));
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

/** Hear it: Sarvam Telugu read-back, else Sarvam English, else the device voice. */
async function hear() {
  if (!live()) { deviceVoice(); return; }
  const r = state.result;
  if (!r || !r.readback) return;
  if (player) { stopPlayer(); return; }
  if ("speechSynthesis" in window && window.speechSynthesis.speaking) { window.speechSynthesis.cancel(); return; }
  if (state.hearing) return;
  state.hearing = true;
  const button = $('[data-action="hear"] span');
  if (button) button.textContent = "Loading…";
  try {
    const tries = [[r.readback.te, "te"], [r.readback.en, "en"]].filter(([text]) => text && text.trim());
    for (const [text, language] of tries) {
      const url = await ttsUrl(text, language);
      if (!url || state.result !== r) continue;
      const played = await playUrl(url);
      if (played === true) return;
      if (played === "blocked") { toast("Tap Hear it again to play"); return; }
    }
    if (state.result !== r) return;
    toast("Sarvam voice isn't available — using the device voice");
    deviceVoice();
  } finally {
    state.hearing = false;
    const label = $('[data-action="hear"] span');
    if (label) label.textContent = "Hear it";
  }
}

/** The device's own voice (speechSynthesis) — demo mode and the last fallback. */
function deviceVoice() {
  const r = state.result;
  if (!r || !r.readback) return;
  if (!("speechSynthesis" in window)) return toast("Voice playback isn't available in this browser");
  const synth = window.speechSynthesis;
  if (synth.speaking) { synth.cancel(); return; }
  const utter = new SpeechSynthesisUtterance(r.readback.en || r.readback.te);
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
  if (s.target === "main") runText(text, state.mode, "voice note");
  else if (s.target === "ask") runText(text, "requirement", "voice note");
  else if (s.target === "fix") amend(text, "say-fix");
}

/** Friendly error card with Retry + "Try a sample" (inside the chit for Say a fix). */
function voiceFailed(target, message) {
  if (target === "fix" && state.result) {
    showChitAlert(message, "say-fix");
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
  if (target === "fix") { const box = $("#fix-text"); if (box) box.value = text; }
}

function setListening(target, on) {
  if (target === "main") {
    $("#mic-wrap").classList.toggle("recording", on);
    $("#rec-meta").hidden = !on;
    ["#mic", "#bar-mic"].forEach((sel) => {
      const b = $(sel);
      b.setAttribute("aria-pressed", String(on));
      b.setAttribute("aria-label", on ? "Stop and make the chit" : (state.mode === "requirement" ? "Start speaking a client requirement" : "Start speaking a property"));
    });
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
  } else {
    const btn = target === "ask" ? $("#ask-mic") : $("#say-fix");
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
  $("#bar-title").textContent = state.mode === "requirement" ? "Speak a client's need" : "Speak a property";
}

function buildWave() {
  const box = $("#wave");
  if (box.children.length !== 32) box.innerHTML = "<span></span>".repeat(32);
  Array.from(box.children).forEach((bar, i) => { bar.style.animationDelay = `${(i % 8) * 90}ms`; bar.style.height = ""; });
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
    bar.style.height = `${6 + Math.random() * 26 * (0.35 + 0.65 * centre)}px`;
  });
  clearTimeout(wave.settle);
  wave.settle = setTimeout(() => {
    Array.from(box.children).forEach((bar) => { bar.style.height = ""; });
    if (session === s) box.classList.add("idle");
  }, 350);
}

function stopWave() {
  clearTimeout(wave.settle);
  const box = $("#wave");
  box.classList.remove("idle");
  Array.from(box.children).forEach((bar) => { bar.style.height = ""; });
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
  const note = { blob, name, audioUrl: URL.createObjectURL(blob) };
  sendNotes([note], r.target === "ask" ? "requirement" : state.mode, r.target);
}

/** Voice notes -> /api/notes -> one RESULT each. Failures -> card with "Try a sample". */
function sendNotes(notes, kind, target = "main") {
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
    if (target === "ask" && list[0] && !list[0].error) $("#ask-input").value = list[0].transcript_en || "";
    showNotes(list);
  });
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
  sendNotes(notes, state.mode, "upload");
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
        bar.style.height = `${4 + (data[i % data.length] / 255) * 28}px`;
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

// ------------------------------------------------------------------ side lists

function listingRow(L) {
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const price = amount ? (sale ? `₹${money(amount)}` : `₹${inr(amount)}/mo`) : "";
  const closed = L.status === "closed";
  return `
    <li class="py-2.5 flex items-center gap-3">
      <span class="text-xs font-semibold text-slate-400 w-10 flex-none">${esc(L.id)}</span>
      <div class="min-w-0 flex-1">
        <p class="text-sm font-semibold truncate">${esc(L.bhk ? `${L.bhk}BHK` : "Flat")} · ${esc(L.locality || "Area?")} <span class="font-normal text-slate-500">${esc(price)}</span></p>
        <p class="text-xs text-slate-500">${sale ? "For sale" : "For rent"} · listed ${esc(shortDate(L.listed_on) || "")}</p>
      </div>
      <span class="text-[11px] rounded-full px-2 py-0.5 ${closed ? "bg-slate-100 text-slate-500" : "bg-indigo-50 text-brand"}">${closed ? "closed" : "active"}</span>
    </li>`;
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
      <span class="w-9 h-9 rounded-full flex items-center justify-center text-white text-[11px] font-bold flex-none" style="background:${colourFor(c.name)}" aria-hidden="true">${esc(initials(c.name))}</span>
      <div class="min-w-0">
        <p class="text-sm font-semibold truncate">${esc(c.name)}</p>
        <p class="text-xs text-slate-500 truncate">${c.deal === "sale" ? "Buy" : "Rent"} · ${esc(need)}</p>
      </div>
    </li>`;
}

async function loadLists() {
  const [listings, clients] = await Promise.all([api("/api/listings"), api("/api/clients")]);
  if (listings.ok) {
    $("#listings-count").textContent = `(${listings.data.length})`;
    $("#listings-list").innerHTML = listings.data.map(listingRow).join("") || '<li class="py-3 text-sm text-slate-500">No listings yet.</li>';
  } else {
    $("#listings-list").innerHTML = `<li class="py-3 text-sm text-slate-500">${esc(listings.error)}</li>`;
  }
  if (clients.ok) {
    $("#clients-count").textContent = `(${clients.data.length})`;
    $("#clients-list").innerHTML = clients.data.map(clientRow).join("");
  }
}

// ------------------------------------------------------------------ boot

function renderSamples() {
  const box = $("#samples");
  if (!state.samples.length) {
    box.innerHTML = '<p class="text-sm text-slate-500">Samples unavailable right now.</p>';
    return;
  }
  box.innerHTML = state.samples.map((s) => {
    const parts = s.title.split(" · ");
    const label = s.kind === "requirement" ? `Client: ${parts.slice(1).join(" · ") || s.title}` : (parts.slice(1).join(" · ") || s.title);
    const tag = s.language === "en" ? "EN" : "TE-EN";
    return `<button type="button" class="tap inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white px-3.5 text-sm font-medium hover:border-brand"
              data-action="sample" data-id="${esc(s.id)}" title="${esc(s.title)}">
              <span class="text-[10px] font-bold tracking-wider text-slate-500 border border-slate-200 rounded px-1">${tag}</span>${esc(label)}
            </button>`;
  }).join("");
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
  const res = await api("/api/samples");
  state.samples = res.ok ? res.data : [];
  renderSamples();
}

function onClick(event) {
  const el = event.target.closest("[data-action], [data-toast]");
  if (!el) return;
  if (el.dataset.toast && !el.dataset.action) { toast(el.dataset.toast); return; }
  const action = el.dataset.action;
  if (action === "sample") runSample(el.dataset.id);
  else if (action === "mode") setMode(el.dataset.mode);
  else if (action === "mic") listen("main");
  else if (action === "ask-mic") listen("ask");
  else if (action === "say-fix") listen("fix");
  else if (action === "hear") hear();
  else if (action === "copy") copyText((state.result && state.result.share && state.result.share.text) || "");
  else if (action === "retry") { if (state.lastAction) state.lastAction(); }
  else if (action === "edit") { state.editing = el.dataset.field; renderResult(state.result, { chitOnly: true }); }
  else if (action === "cancel-edit") { state.editing = null; renderResult(state.result, { chitOnly: true }); }
  else if (action === "close-result" || action === "new-listing") {
    clearResults();
    if (action === "new-listing") setMode("listing");
  } else if (action === "close-matches") {
    state.matchesHidden = true;
    $("#matches-card").innerHTML = state.result ? hiddenMatches() : emptyMatches();
  } else if (action === "show-matches") {
    state.matchesHidden = false;
    if (state.result) $("#matches-card").innerHTML = matchesHTML(state.result);
  } else if (action === "open-note") {
    openNote(Number(el.dataset.index));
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
    runText(text, state.mode);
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
}

function onKey(event) {
  if (event.key === "Escape" && state.editing) {
    state.editing = null;
    renderResult(state.result, { chitOnly: true });
  }
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && event.target.matches("textarea")) {
    event.target.form.requestSubmit();
  }
}

function boot() {
  $("#result-card").innerHTML = emptyChit();
  $("#matches-card").innerHTML = emptyMatches();
  document.addEventListener("click", onClick);
  document.addEventListener("submit", onSubmit);
  document.addEventListener("change", onChange);
  document.addEventListener("keydown", onKey);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && session) stopListening(session);
    if (document.hidden && recording) stopRecording(recording);
  });
  if ("speechSynthesis" in window) window.speechSynthesis.getVoices();
  loadHealth();
  loadSamples();
  loadLists();
}

document.addEventListener("DOMContentLoaded", boot);

// A RESULT on screen (ported from the classic page's chit): field chips with inline fixes,
// what we heard, read-back, matches with score bars, and the send buttons.
// `view` = {editing: field|null, via: "voice note"|..., changed: {field: old}|null, localities: []}

import {
  CHOICES, FIELD_ICON, MONEY_FIELDS, NUMBER_FIELDS, choiceLabel, colourFor, display, esc,
  firstName, freshnessChips, icon, initials, inr, ms, money,
} from "../ui.js";
import { scoreRing } from "./kit.js";

/** F13: field chips in groups. Anything to check comes first, in its own group. */
const CHIP_GROUPS = [
  ["Basics", ["deal", "property_type", "bhk", "locality", "localities", "area_sqft", "floor"]],
  ["Money", ["rent", "price", "deposit", "maintenance", "budget"]],
  ["Details", ["furnishing", "facing", "parking", "tenant", "available_from", "move_in"]],
  ["Owner & notes", ["owner_name", "name", "notes"]],
];

function secLabel(n, text, side = "") {
  return `<h3 class="sec-label"><span class="n" aria-hidden="true">0${n}</span>${esc(text)}${side ? `<span class="side">${side}</span>` : ""}</h3>`;
}

/** The read-back in the broker's language: Hindi-English / Kannada-English for a hi-en / kn-en note, else Telugu-English. */
function mainReadback(r) {
  if (r.language === "kn-en" && r.readback.kn) return r.readback.kn;
  return r.language === "hi-en" && r.readback.hi ? r.readback.hi : r.readback.te;
}

function splitQuestion(q) {
  const [en, te] = String(q || "").split(" / ");
  return { en: en || "", te: te || "" };
}

function checkQuestion(r, field) {
  const check = (r.checks || []).find((c) => c.field === field);
  return check ? check.question : null;
}

function editorHTML(field, value, view, { autofocus = false, cancel = true } = {}) {
  const id = `fix-${field}`;
  const cls = "field flex-1 min-w-0 !h-11 !py-0 !rounded-xl !text-sm";
  let control;
  if (CHOICES[field]) {
    const opts = CHOICES[field].map(([v, label]) => `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(label)}</option>`).join("");
    control = `<select id="${id}" name="value" class="${cls}"><option value="">Choose…</option>${opts}</select>`;
  } else if (field === "available_from") {
    control = `<input id="${id}" name="value" type="date" value="${esc(value || "")}" class="${cls}">`;
  } else if (field === "locality") {
    const list = (view.localities || []).length ? 'list="loc-list"' : "";
    control = `<input id="${id}" name="value" type="text" ${list} value="${esc(value || "")}" placeholder="Area name" class="${cls}">`;
  } else {
    const numeric = NUMBER_FIELDS.includes(field);
    const placeholder = MONEY_FIELDS.includes(field) ? "e.g. 28000 or 28k" : (numeric ? "Number" : "Type it");
    control = `<input id="${id}" name="value" type="text" ${numeric ? 'inputmode="numeric"' : ""} value="${esc(value ?? "")}" placeholder="${placeholder}" class="${cls}">`;
  }
  return `
    <form class="fix-form mt-2 flex gap-1.5" data-field="${esc(field)}">
      <label for="${id}" class="sr-only">New value</label>
      ${control}
      <button type="submit" class="btn-ink !px-4 !min-h-[44px]">Save</button>
      ${cancel ? `<button type="button" class="icon-btn flex-none" data-action="cancel-edit" aria-label="Cancel">${icon("close", "w-5 h-5")}</button>` : ""}
    </form>
    ${autofocus ? "<span data-autofocus hidden></span>" : ""}`;
}

function chipHTML(r, f, view) {
  const editable = r.kind === "listing";
  const changed = view.changed || {};
  const isChanged = Object.prototype.hasOwnProperty.call(changed, f.name);
  const wide = ["notes", "locality", "localities"].includes(f.name) || f.status === "yellow" || f.status === "red"
    || view.editing === f.name ? "col-span-2" : "";
  const shown = display(f.name, f.value);
  const old = isChanged ? ` <s class="old text-xs text-slate-500">${esc(changed[f.name] || "not said")}</s>` : "";
  let body;
  if (editable && view.editing === f.name) {
    body = `<p class="chip-value">${esc(shown || "")}</p>${editorHTML(f.name, f.value, view, { autofocus: true })}`;
  } else if (f.status === "yellow") {
    const q = splitQuestion(checkQuestion(r, f.name) || f.question);
    const disagree = Boolean(checkQuestion(r, f.name));
    const ask = editable ? "say it or type it" : "ask the client";
    const todo = disagree ? `Check the ${f.label.toLowerCase()} — two numbers were heard`
      : f.check ? `Check: ${f.check.replace(/ — check it$/, "")}`
      : (shown ? `${f.label} not said — ${ask}` : `${f.label} missing — ${ask}`);
    body = `
      <p class="chip-todo">${esc(todo)}</p>
      ${shown ? `<p class="chip-value mt-0.5">${disagree || f.check ? "Kept" : "Guessed"}: ${esc(shown)}${old}</p>` : ""}
      <p class="chip-q mt-0.5">${esc(q.en)}${q.te ? ` · <span>${esc(q.te)}</span>` : ""}</p>
      ${editable ? editorHTML(f.name, f.value, view, { cancel: false }) : ""}`;
  } else if (f.status === "red") {
    const options = (f.options || view.localities || []).map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
    const q = splitQuestion(f.question);
    body = `
      <p class="chip-todo">Area not recognised — pick it below</p>
      <p class="chip-q mt-0.5">${esc(q.en)}${q.te ? ` · ${esc(q.te)}` : ""}</p>
      ${editable ? `<label class="sr-only" for="loc-pick-${esc(f.name)}">Pick the area</label>
        <select id="loc-pick-${esc(f.name)}" data-fix="${esc(f.name)}" class="field mt-2 !h-11 !py-0 !rounded-xl !text-sm !border-brick">
          <option value="">Pick the area…</option>${options}</select>` : ""}
      ${editable && f.heard ? `<button type="button" class="btn-outline btn-sm mt-2 w-full" data-action="add-area" data-name="${esc(f.heard)}">${icon("plus", "w-4 h-4")} ${esc(f.add_label)}</button>` : ""}`;
  } else if (f.status === "grey") {
    body = editable
      ? `<button type="button" class="tap w-full text-left text-sm text-slate-500" data-action="edit" data-field="${esc(f.name)}" aria-label="Add ${esc(f.label)}">Not said · <span class="font-semibold text-ink underline underline-offset-2">Add</span></button>`
      : '<p class="text-sm text-slate-500">Not said</p>';
  } else {
    body = editable
      ? `<button type="button" class="tap w-full text-left chip-value truncate" data-action="edit" data-field="${esc(f.name)}" aria-label="Change ${esc(f.label)}: ${esc(shown)}">${esc(shown)}${old}</button>`
      : `<p class="chip-value truncate">${esc(shown)}</p>`;
  }
  return `
    <div class="chip st-${esc(f.status)} ${wide}${isChanged ? " flash" : ""}" data-chip="${esc(f.name)}">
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
  const audio = r.audio_url
    ? `<audio controls preload="none" src="${esc(r.audio_url)}" class="w-full mt-1 mb-2 h-10" aria-label="Play the voice note"></audio>` : "";
  return `
    <div class="transcript">
      ${r.source === "sample" ? '<p class="mb-2"><span class="demo-tag">Demo: saved transcript</span></p>' : ""}
      ${audio}
      <p class="orig">${heardHTML(original, r.heard)}</p>
      ${original.trim() === english.trim() ? "" : `<p class="en">${esc(english)}</p>`}
    </div>`;
}

function timingHTML(t) {
  if (!t || !t.total) return "";
  const chips = [["Speech", t.stt], ["Read", t.parse], ["Match", t.match], ["Total", t.total]];
  if (t.convert !== undefined) chips.unshift(["Audio", t.convert]);
  return `<div class="timings" aria-label="Timings">${chips.map(([k, v]) => `<span>${k} <b>${ms(v)}</b></span>`).join("")}</div>`;
}

/** The chips, grouped: "To check" first, then Basics / Money / Details / Owner & notes. */
function groupedChips(r, fields, view) {
  const editing = (f) => view.editing === f.name;
  const check = fields.filter((f) => (f.status === "yellow" || f.status === "red") && !editing(f));
  const rest = fields.filter((f) => !check.includes(f));
  const known = new Set(CHIP_GROUPS.flatMap(([, names]) => names));
  const groups = CHIP_GROUPS.map(([title, names]) => [title, rest.filter((f) => names.includes(f.name))]);
  const extra = rest.filter((f) => !known.has(f.name));
  if (extra.length) groups[2][1].push(...extra);
  const block = (title, list, badge = "") => (list.length ? `
    <div class="chip-group" role="group" aria-label="${esc(title)}">
      <p class="chip-group-title">${esc(title)}${badge}</p>
      <div class="chips">${list.map((f) => chipHTML(r, f, view)).join("")}</div>
    </div>` : "");
  return block("To check", check, check.length ? ` <span class="tag tag-amber">${check.length}</span>` : "")
    + groups.map(([title, list]) => block(title, list)).join("");
}

/** A made-up skyline for the listing header (no real photo is ever stored): windows lit by the id. */
function skyline(seed) {
  let h = 7;
  for (const c of String(seed || "L")) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const lit = (i) => ((h >> (i % 24)) & 1) === 1;
  const win = (x0, y0, cols, rows, gap) => Array.from({ length: cols * rows }, (_, i) =>
    `<rect class="w${lit(i + x0) ? "" : " off"}" x="${x0 + (i % cols) * gap}" y="${y0 + Math.floor(i / cols) * gap}" width="7" height="9" rx="1.5"/>`).join("");
  return `<svg class="ld-sky" viewBox="0 0 400 240" preserveAspectRatio="xMaxYMax slice" aria-hidden="true">
    <circle class="sun" cx="330" cy="58" r="26"/>
    <rect class="b1" x="168" y="96" width="70" height="160" rx="4"/>
    <rect class="b2" x="236" y="64" width="92" height="190" rx="4"/>${win(250, 80, 5, 9, 15)}
    <rect class="b1" x="322" y="120" width="80" height="130" rx="4"/>${win(334, 134, 4, 6, 15)}
    <rect class="b2" x="120" y="150" width="54" height="100" rx="4"/>${win(130, 162, 3, 4, 14)}
  </svg>`;
}

/** Quick facts on the cover: area, floor, furnishing, parking (only what was said). */
function coverFacts(L) {
  const facts = [
    ["area", L.area_sqft ? `${inr(L.area_sqft)} sq ft` : null],
    ["floor", display("floor", L.floor)],
    ["sofa", L.furnishing ? choiceLabel("furnishing", L.furnishing) : null],
    ["car", L.parking && L.parking !== "none" ? choiceLabel("parking", L.parking) : null],
    ["users", L.tenant ? choiceLabel("tenant", L.tenant) : null],
  ].filter(([, v]) => v);
  return facts.map(([ico, v]) => `<span>${icon(ico)}${esc(v)}</span>`).join("");
}

/** The photo-card header of a listing. */
function coverHTML(r, h, fields) {
  const L = r.listing || {};
  const greens = fields.filter((f) => f.status === "green").length;
  const pct = fields.length ? Math.round((greens / fields.length) * 100) : 0;
  const cls = `${L.deal === "sale" ? " sale" : ""}${L.status === "closed" ? " closed" : ""}`;
  return `
    <div class="ld-cover${cls}">
      ${skyline(r.id)}
      <div class="ld-top"><span class="pill">${esc(h.pill)}</span><span class="id-tag">${esc(r.id || "")}</span>${freshnessChips(L)}</div>
      <div>
        <h1 class="big-title min-w-0" tabindex="-1" data-page-title>${esc(h.title)}</h1>
        <p class="ld-price mt-3">${esc(h.big)}${h.small ? `<small>${esc(h.small)}</small>` : ""}</p>
      </div>
      <div class="flex flex-wrap items-end justify-between gap-3">
        <div class="ld-facts">${coverFacts(L)}</div>
        <p class="ld-progress" aria-label="${greens} of ${fields.length} details known"><span aria-hidden="true">${greens}/${fields.length} details</span><span class="ld-bar" aria-hidden="true"><i style="width:${pct}%"></i></span></p>
      </div>
    </div>`;
}

/** Title, deal pill and the big amount for a RESULT. */
export function headline(r) {
  if (r.kind === "requirement") {
    const q = r.requirement || {};
    const bhk = q.bhk && q.bhk.length ? `${q.bhk.join(" or ")}BHK` : "Any BHK";
    const where = q.localities && q.localities.length ? q.localities.join(" / ") : "Any area";
    const big = q.budget ? `₹${money(q.budget)}` : "Budget?";
    const small = q.budget ? (q.deal === "sale" ? "budget" : "/month budget") : "";
    const who = q.name ? `Client · ${display("name", q.name)}` : "Client requirement";
    return { title: `${bhk} · ${where}`, pill: who, big, small };
  }
  const L = r.listing;
  const type = (L.property_type || "flat") === "flat" ? "Flat" : choiceLabel("property_type", L.property_type);
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const big = amount ? (sale ? `₹${money(amount)}` : `₹${inr(amount)}`) : (sale ? "Price?" : "Rent?");
  return { title: `${L.bhk ? `${L.bhk}BHK` : type} · ${L.locality || "Area?"}`, pill: sale ? "For sale" : "For rent", big, small: !sale && amount ? "/month" : "" };
}

/** The listing card: heard, the listing, chips, Hear it, Say a fix, Type a fix. */
export function chitHTML(r, view) {
  const h = headline(r);
  const fields = r.fields || [];
  const greens = fields.filter((f) => f.status === "green").length;
  const todo = fields.filter((f) => f.status === "yellow" || f.status === "red").length;
  const L = r.listing || {};
  const heard = (r.transcript_original || r.transcript_en) ? `
      <section class="story-sec" aria-label="What we heard">
        ${secLabel(1, "What we heard", esc(r.timings_ms && r.timings_ms.total ? ms(r.timings_ms.total) : ""))}
        ${transcriptHTML(r)}
        ${timingHTML(r.timings_ms)}
      </section>` : "";
  const readback = r.readback ? `
      <p class="readback">“${esc(mainReadback(r))}”</p>
      ${r.readback.en && r.readback.en !== r.readback.te ? `<p class="readback-en">${esc(r.readback.en)}</p>` : ""}` : "";
  return `
    <article class="story-card" aria-label="${esc(h.title)}">
      ${coverHTML(r, h, fields)}
      ${heard}
      <section class="story-sec" aria-label="The listing">
        ${secLabel(heard ? 2 : 1, "The listing", `<span class="stamp">✓ ${greens} field${greens === 1 ? "" : "s"}${view.via ? ` from 1 ${esc(view.via)}` : ""}</span>`)}
        ${readback}
        <p class="todo-line ${todo ? "" : "ok"}"><span class="dot" aria-hidden="true"></span>${todo
          ? `${todo} thing${todo === 1 ? "" : "s"} to check — fix ${todo === 1 ? "it" : "them"} below, by voice or typing`
          : "All the must-have details are here. Ready to send."}</p>
        <div class="mt-4">${groupedChips(r, fields, view)}</div>
        <div class="actions">
          <button type="button" class="btn-outline" data-action="hear" aria-label="Hear the read-back">${icon("speaker", "w-4 h-4")} <span>Hear it</span></button>
          <button type="button" id="say-fix" class="btn-outline" data-action="say-fix" aria-pressed="false" aria-label="Say a fix">${icon("mic", "w-4 h-4")} <span>Say a fix</span></button>
        </div>
        <form id="fix-text-form" class="mt-3 flex gap-2">
          <label for="fix-text" class="sr-only">Type a fix</label>
          <input id="fix-text" type="text" class="field flex-1 min-w-0 !h-12 !py-0 !rounded-full !text-sm" placeholder="Type a fix, e.g. rent 27 thousand">
          <button type="submit" class="btn-outline">Fix it</button>
        </form>
        <div id="chit-alert"></div>
      </section>
    </article>`;
}

function scoreBar(score) {
  return scoreRing(score);
}

function reasonHTML(reason) {
  const mark = reason.charAt(0);
  const style = { "✓": "text-ink", "~": "text-slate-500", "✗": "text-chilli", "?": "text-slate-500" }[mark] || "text-slate-500";
  return `<li class="flex gap-1.5"><span class="${style} font-bold w-3 flex-none" aria-hidden="true">${esc(mark)}</span><span>${esc(reason.slice(1).trim())}</span></li>`;
}

/** One match: a client (for a listing) or a flat (for a requirement). */
export function matchRow(r, m, i, { clientName = "", clientId = "" } = {}) {
  const best = i === 0;
  const isListing = r.kind === "listing";
  const name = isListing ? m.name : m.title;
  const label = isListing ? display("name", m.name) : m.title;
  const avatar = isListing ? initials(m.name) : esc(String(m.listing_id || "").replace(/^L0*/, "") || "?");
  const sample = isListing && /\(sample\)/i.test(m.name) ? '<span class="text-xs font-normal text-slate-500"> (sample)</span>' : "";
  const client = isListing ? firstName(m.name) : firstName(clientName || (r.requirement && r.requirement.name) || "");
  const send = isListing ? `Send to ${client || "client"} on WhatsApp`
    : (client ? `Send this flat to ${client} on WhatsApp` : "Send this flat on WhatsApp");
  // "Send on WhatsApp" also starts a deal (stage sent) for a saved listing + saved client (F08).
  const dealListing = isListing ? (r.id || (r.listing && r.listing.id) || "") : (m.listing_id || "");
  const dealClient = isListing ? (m.client_id || "") : clientId;
  const dealAttrs = dealListing && dealClient ? ` data-deal-listing="${esc(dealListing)}" data-deal-client="${esc(dealClient)}"` : "";
  const open = !isListing && m.listing_id ? `<a href="#/listings/${esc(m.listing_id)}" class="id-tag underline underline-offset-2">${esc(m.listing_id)} · open</a>` : "";
  return `
    <li class="match ${best ? "best" : ""}">
      <span class="match-rank" aria-hidden="true">${i + 1}</span>
      ${best ? '<span class="ribbon">Best fit</span>' : ""}
      <div class="flex items-center gap-3">
        <span class="av" style="background:${colourFor(name)}" aria-hidden="true">${avatar}</span>
        <div class="min-w-0 flex-1">
          <p class="font-semibold leading-tight truncate" title="${esc(label)}">${esc(label)}${sample}</p>
          ${open}
        </div>
        ${scoreBar(m.score)}
      </div>
      <ul class="mt-2.5 space-y-1 text-sm text-slate-700">${(m.reasons || []).map(reasonHTML).join("")}</ul>
      <a href="${esc(m.whatsapp_url)}" target="_blank" rel="noopener" class="${best ? "btn-solid" : "btn-outline"} w-full mt-3" data-toast="Opening WhatsApp"${dealAttrs}>
        ${icon("chat", "w-5 h-5")} ${esc(send)}
      </a>
    </li>`;
}

/** Status buttons for a saved listing: Mark rented/sold, or Available again. */
function statusHTML(L) {
  if (!L || !L.id) return "";
  const sale = L.deal === "sale";
  return L.status === "closed"
    ? `<button type="button" class="btn-outline" data-action="status" data-cmd="available again">${icon("undo", "w-4 h-4")} Available again</button>`
    : `<button type="button" class="btn-ink" data-action="status" data-cmd="${sale ? "sold" : "rented out"}">${icon("check", "w-4 h-4")} Mark ${sale ? "sold" : "rented"}</button>`;
}

/** Clients who fit + Send (listing). */
export function tailHTML(r) {
  const rows = (r.matches || []).map((m, i) => matchRow(r, m, i)).join("");
  const s = r.share || {};
  const count = (r.matches || []).length;
  return `
    <div class="story-tail">
      <section class="story-sec" aria-label="Clients who fit">
        ${secLabel(3, "Clients who fit", count ? `Top ${count} of your saved clients` : "")}
        ${rows ? `<ul class="matches stagger mt-4">${rows}</ul>` : `<div class="py-5 text-center"><p class="text-sm text-slate-600">No saved client fits yet (score 50+). Post it to your broker group below.</p>
          <a href="#/clients" class="btn-outline mt-3">Add a client</a></div>`}
      </section>
      <section class="story-sec" aria-label="Send">
        ${secLabel(4, "Send", "Phone numbers are never shared")}
        <div class="send-grid sm:grid-cols-2">
          <a href="${esc(s.whatsapp_url)}" target="_blank" rel="noopener" class="btn-ink" data-toast="Opening WhatsApp">${icon("chat", "w-4 h-4")} Share listing</a>
          <a href="${esc(s.group_whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline" data-toast="Opening WhatsApp">${icon("group", "w-4 h-4")} Post to broker group</a>
          <button type="button" class="btn-outline" data-action="share-card">${icon("image", "w-4 h-4")} Share card</button>
          <button type="button" class="btn-outline" data-action="copy">${icon("copy", "w-4 h-4")} Copy text</button>
        </div>
        <details class="preview">
          <summary>See the messages first</summary>
          <pre>${esc(s.text)}</pre>
          <pre>${esc(s.group_text)}</pre>
        </details>
      </section>
      <section class="story-sec" aria-label="Status">
        ${secLabel(5, "Status", r.listing && r.listing.status === "closed" ? "Closed" : "Active")}
        <div class="actions">${statusHTML(r.listing)}</div>
      </section>
    </div>`;
}

/** What the client asked for: neutral pills for heard fields, questions for missing ones. */
function needsHTML(r) {
  const fields = r.fields || [];
  const pills = fields
    .filter((f) => f.status === "green" && !["deal", "name", "bhk", "localities", "budget"].includes(f.name))
    .map((f) => `<span class="inline-flex items-center gap-1 rounded-full border border-slate-300 bg-bone px-2.5 py-1 text-xs font-semibold">${icon(FIELD_ICON[f.name] || "note", "w-3.5 h-3.5")}${esc(display(f.name, f.value))}</span>`)
    .join("");
  const asks = fields.filter((f) => f.status === "yellow" || f.status === "red").map((f) => {
    const q = splitQuestion(f.question);
    return `<div class="chip st-${esc(f.status)}"><p class="text-sm font-semibold">${esc(q.te || q.en)}</p>${q.te ? `<p class="text-xs text-slate-600">${esc(q.en)}</p>` : ""}</div>`;
  }).join("");
  return `${pills ? `<div class="mt-3 flex flex-wrap gap-1.5">${pills}</div>` : ""}${asks ? `<div class="mt-3 grid gap-2">${asks}</div>` : ""}`;
}

/** A client requirement and the flats that fit (Ask your inventory). `save` adds "Save as client". */
export function askHTML(r, { save = true } = {}) {
  const h = headline(r);
  const matches = r.matches || [];
  const rows = matches.map((m, i) => matchRow(r, m, i)).join("");
  const s = r.share || {};
  const count = matches.length ? `${matches.length} flat${matches.length === 1 ? "" : "s"} fit` : "No flat fits yet";
  return `
    <article class="story-card" style="border-radius:var(--radius)" aria-label="Matches for ${esc(h.title)}">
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
        ${needsHTML(r)}
        ${r.transcript_original || r.transcript_en ? transcriptHTML(r) : ""}
        ${timingHTML(r.timings_ms)}
        ${save ? `<button type="button" class="btn-solid w-full mt-4" data-action="save-client">${icon("plus", "w-4 h-4")} Save as client</button>` : ""}
      </section>
      <section class="story-sec">
        ${secLabel(2, "Flats that fit", esc(count))}
        ${r.readback ? `<p class="readback">“${esc(mainReadback(r))}”</p>` : ""}
        <div class="actions !mt-3">
          <button type="button" class="btn-outline" data-action="ask-hear" aria-label="Hear the summary of matches">${icon("speaker", "w-4 h-4")} <span>Hear it</span></button>
        </div>
        ${rows ? `<ul class="matches stagger mt-5">${rows}</ul>` : `<div class="mt-3 rounded-2xl border border-dashed border-slate-300 p-4 text-center">
          <p class="text-sm font-medium">No listing scores 50+ for this client yet.</p>
          <p class="text-xs text-slate-600 mt-0.5">Post the requirement to your broker group instead.</p></div>`}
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

/** Skeleton for a listing result. */
export function resultSkeleton() {
  const chips = Array.from({ length: 6 }, () => '<span class="sk h-14"></span>').join("");
  return `
    <div class="story-card" style="border-radius:var(--radius)" aria-busy="true" aria-label="Loading the listing">
      <span class="sk h-[220px] w-full"></span>
      <div class="story-sec"><span class="sk h-10 w-2/3"></span><span class="sk h-6 w-1/3 mt-3"></span>
        <div class="chips">${chips}</div></div>
    </div>`;
}

// Deal cards + their actions (F08): Move stage, Set visit time, Mark closed (amount), Lost.
// Used by #/deals, Home's money card, and the listing and client pages.

import { api, sayLang } from "../api.js";
import { $, closeSheet, confirmSheet, esc, icon, inr, reducedMotion, sheet, toast } from "../ui.js";

export const STAGES = ["new", "sent", "visit", "negotiating", "closed", "lost"];
export const OPEN = ["new", "sent", "visit", "negotiating"];
export const STAGE_LABEL = { new: "New", sent: "Sent", visit: "Visit", negotiating: "Negotiating", closed: "Closed", lost: "Lost" };
const STAGE_TAG = { new: "tag-paper", sent: "tag-paper", visit: "tag-saffron", negotiating: "tag-amber", closed: "tag-green", lost: "tag-closed" };
const DAY_MS = 86400000;

export const rupees = (n) => `₹${inr(Math.round(Number(n) || 0))}`;
const plainName = (name) => String(name || "Client").replace(/\s*\((sample|demo)\)/i, "").trim();

function parseLocal(iso) {
  if (!iso) return null;
  const [d, t = "00:00"] = String(iso).split("T");
  const [y, m, day] = d.split("-").map(Number);
  const [h, min] = t.split(":").map(Number);
  return { date: new Date(y, m - 1, day, h || 0, min || 0), hasTime: String(iso).includes("T") };
}

/** '2026-12-10T17:00' -> 'Today 5 PM' / 'Tomorrow 11 AM' / 'Sat 12 Dec, 10:30 AM'. */
export function whenText(iso) {
  const p = parseLocal(iso);
  if (!p) return "";
  const d = p.date;
  const start = new Date(); start.setHours(0, 0, 0, 0);
  const diff = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - start) / DAY_MS);
  const day = diff === 0 ? "Today" : diff === 1 ? "Tomorrow" : diff === -1 ? "Yesterday"
    : d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
  if (!p.hasTime) return day;
  const h = d.getHours() % 12 || 12;
  const min = d.getMinutes() ? `:${String(d.getMinutes()).padStart(2, "0")}` : "";
  return `${day}${diff > 1 || diff < -1 ? "," : ""} ${h}${min} ${d.getHours() < 12 ? "AM" : "PM"}`;
}

/** How long ago the deal last moved to `stage`: '2 days ago'. */
export function sinceText(deal, stage = deal.stage) {
  const hit = [...(deal.history || [])].reverse().find((h) => h.to === stage);
  const p = parseLocal(hit && hit.at);
  if (!p) return "";
  const days = Math.floor((Date.now() - p.date.getTime()) / DAY_MS);
  if (days <= 0) return "today";
  return days === 1 ? "yesterday" : `${days} days ago`;
}

function amountHTML(d) {
  if (d.stage === "closed") {
    return `<p class="deal-amt">${esc(rupees(d.commission_earned))}<span class="deal-amt-note">earned</span></p>`;
  }
  if (d.commission_expected === null || d.commission_expected === undefined) {
    return `<p class="deal-amt deal-amt-none">₹ —<span class="deal-amt-note">no price yet</span></p>`;
  }
  return `<p class="deal-amt${d.stage === "lost" ? " line-through opacity-60" : ""}">${esc(rupees(d.commission_expected))}<span class="deal-amt-note">estimate${d.split_pct && d.split_pct < 100 ? ` · ${esc(d.split_pct)}% split` : ""}</span></p>`;
}

function nextHTML(d) {
  if (d.next_action_at) {
    return `<p class="deal-next">${icon("calendar", "w-4 h-4 flex-none")}<span><b>${esc(whenText(d.next_action_at))}</b> · ${esc(d.next_action_note || "Next step")}</span></p>`;
  }
  if (d.stage === "sent") return `<p class="deal-next deal-next-warn">${icon("chat", "w-4 h-4 flex-none")}<span>Sent ${esc(sinceText(d, "sent"))} · no reply yet</span></p>`;
  return "";
}

/** A co-deal from Cheeti Network: partner, my share, the Cheeti fee note. */
function networkHTML(d) {
  const n = d.network;
  if (!n) return "";
  return `<p class="deal-net">${icon("network", "w-4 h-4 flex-none")}<span>Co-deal with <b>${esc(n.partner_name)}</b> · your share ${esc(n.split_pct)}%${n.agreed_by_both ? " · split agreed by both" : ""}</span></p>
    ${n.codeal_url ? `<a href="${esc(n.codeal_url)}" class="btn-ghost btn-sm mt-1">${icon("shield", "w-4 h-4")} SafeSplit · agreement &amp; money</a>` : ""}
    ${n.fee ? `<p class="text-xs font-semibold mt-1 font-num">${esc(n.fee.line)}</p>` : ""}
    <p class="net-fee mt-1">${esc(n.fee_note)}</p>`;
}

/** One deal card. */
export function dealCard(d) {
  const open = OPEN.includes(d.stage);
  const client = d.client || {};
  const listing = d.listing || {};
  const clientLink = client.id ? `<a href="#/clients/${esc(client.id)}" class="font-semibold underline-offset-2 hover:underline">${esc(plainName(client.name))}</a>` : `<span class="font-semibold">${esc(plainName(client.name))}</span>`;
  return `
    <li class="deal-card" data-deal="${esc(d.id)}">
      <div class="flex items-start justify-between gap-3">
        <div class="min-w-0">
          <p class="flex flex-wrap items-center gap-1.5"><span class="tag ${STAGE_TAG[d.stage] || ""}">${esc(STAGE_LABEL[d.stage] || d.stage)}</span><span class="id-tag">${esc(d.id)}</span></p>
          <p class="deal-who mt-1.5">${clientLink} <span aria-label="and" class="text-slate-500">↔</span> <a href="${d.network ? "#/network" : `#/listings/${esc(listing.id)}`}" class="underline-offset-2 hover:underline"><span class="font-semibold">${esc(listing.id)}</span> ${esc(listing.title || "")}</a></p>
        </div>
        <button type="button" class="deal-amt-btn" data-deal-action="estimate" data-id="${esc(d.id)}" aria-label="Change the commission for ${esc(d.id)}">${amountHTML(d)}</button>
      </div>
      ${networkHTML(d)}
      ${nextHTML(d)}
      <div class="deal-btns">
        <button type="button" class="btn-outline btn-sm" data-deal-action="move" data-id="${esc(d.id)}">${icon("deals", "w-4 h-4")} Move stage</button>
        ${open ? `<button type="button" class="btn-outline btn-sm" data-deal-action="visit" data-id="${esc(d.id)}">${icon("calendar", "w-4 h-4")} Set visit time</button>
        <button type="button" class="btn-ink btn-sm" data-deal-action="close" data-id="${esc(d.id)}">${icon("check", "w-4 h-4")} Mark closed</button>
        <button type="button" class="btn-outline btn-sm deal-lost" data-deal-action="lost" data-id="${esc(d.id)}">Lost</button>` : ""}
      </div>
    </li>`;
}

export function dealList(deals) {
  return `<ul class="deal-list">${deals.map(dealCard).join("")}</ul>`;
}

/** Count a number up from 0 (no animation with reduced motion). */
export function countUp(el, to, format = rupees) {
  const target = Math.round(Number(to) || 0);
  if (!el) return;
  if (reducedMotion() || !target) { el.textContent = format(target); return; }
  const start = performance.now();
  const ms = 900;
  const step = (now) => {
    const t = Math.min(1, (now - start) / ms);
    el.textContent = format(target * (1 - Math.pow(1 - t, 3)));
    if (t < 1 && document.contains(el)) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function tomorrowAt(hour) {
  const d = new Date(Date.now() + DAY_MS);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(hour)}:00`;
}

/** Wire the deal buttons inside `root`. `find(id)` gives the deal; `changed(deal)` after a save. */
export function bindDeals(root, { find, changed }) {
  const patch = async (id, body, done) => {
    const res = await api(`/api/deals/${encodeURIComponent(id)}`, { method: "PATCH", body });
    if (res.status === 409 && res.data && res.data.need === "sign") { signFirst(res.data); return false; }
    if (!res.ok) { toast(res.error); return false; }
    closeSheet();
    if (done) toast(done);
    changed(res.data);
    return true;
  };

  const moveSheet = (d) => {
    const s = sheet({
      title: `Move ${d.id} to…`,
      body: `<div class="grid grid-cols-2 gap-2">${STAGES.map((st) => `<button type="button" class="${st === d.stage ? "btn-ink" : "btn-outline"}" data-stage="${st}" ${st === d.stage ? 'aria-current="true"' : ""}>${esc(STAGE_LABEL[st])}</button>`).join("")}</div>`,
    });
    s.el.addEventListener("click", (event) => {
      const b = event.target.closest("[data-stage]");
      if (!b) return;
      if (b.dataset.stage === "closed") { closeSheet(); closedSheet(d); return; }
      patch(d.id, { stage: b.dataset.stage }, `Moved to ${STAGE_LABEL[b.dataset.stage]}`);
    });
  };

  const visitSheet = (d) => {
    const s = sheet({
      title: "Set visit time",
      body: `<form data-visit-form class="grid gap-3">
          <label class="text-sm text-slate-700" for="visit-at">When</label>
          <input id="visit-at" type="datetime-local" class="field" required value="${esc(d.next_action_at && d.next_action_at.includes("T") ? d.next_action_at : tomorrowAt(11))}" autofocus>
          <label class="text-sm text-slate-700" for="visit-note">Note</label>
          <input id="visit-note" type="text" class="field" maxlength="120" value="${esc(d.next_action_note || "Site visit")}">
          <button type="submit" class="btn-ink w-full">Save visit</button>
        </form>`,
    });
    $("[data-visit-form]", s.el).addEventListener("submit", (event) => {
      event.preventDefault();
      const at = $("#visit-at", s.el).value;
      if (!at) { toast("Pick a day and time"); return; }
      patch(d.id, { stage: "visit", next_action_at: at, next_action_note: $("#visit-note", s.el).value }, `Visit set · ${whenText(at)}`);
    });
  };

  const amountSheet = (d, { title, field, button, stage = null, done }) => {
    const start = field === "commission_earned" ? (d.commission_earned ?? d.commission_expected) : d.commission_expected;
    const s = sheet({
      title,
      body: `<form data-amount-form class="grid gap-3">
          <label class="text-sm text-slate-700" for="deal-amount">Commission in ₹${field === "commission_expected" ? ` <span class="text-slate-500">(estimate: ${esc(d.estimate ? rupees(d.estimate) : "no price yet")})</span>` : ""}</label>
          <input id="deal-amount" type="text" inputmode="numeric" class="field font-num text-xl" value="${esc(start ?? "")}" placeholder="28000 or 28k" autofocus>
          <button type="submit" class="btn-ink w-full">${esc(button)}</button>
        </form>`,
    });
    $("[data-amount-form]", s.el).addEventListener("submit", (event) => {
      event.preventDefault();
      const value = $("#deal-amount", s.el).value.trim();
      const body = { [field]: value === "" ? null : value };
      if (stage) body.stage = stage;
      patch(d.id, body, done);
    });
  };
  /** SafeSplit: a network deal can't close before both signed the agreement. */
  const signFirst = (data) => {
    sheet({
      title: "Sign the agreement first",
      body: `<p class="text-[15px] text-slate-700">${esc((data.say && (data.say[sayLang()] || data.say.en)) || data.error)}</p>
        <a href="${esc(data.link)}" class="btn-ink w-full mt-4" data-sheet-close autofocus>${icon("lock", "w-4 h-4")} Open the agreement</a>`,
    });
  };

  /** A network deal: who collected the whole commission (both shares)? */
  const networkClosedSheet = (d) => {
    const s = sheet({
      title: `Mark ${d.id} closed`,
      body: `<form data-net-close class="grid gap-3">
          <label class="text-sm text-slate-700" for="net-total">Total commission in ₹ (both shares)</label>
          <input id="net-total" type="text" inputmode="numeric" class="field font-num text-xl" value="${esc(d.estimate && d.split_pct ? Math.round(d.estimate * 100 / d.split_pct) : "")}" placeholder="29000" autofocus>
          <fieldset class="grid gap-2"><legend class="text-sm text-slate-700">Who collected it?</legend>
            <label class="ss-radio"><input type="radio" name="collected" value="me" checked> I collected it</label>
            <label class="ss-radio"><input type="radio" name="collected" value="partner"> ${esc(d.network.partner_name)} collected it</label>
          </fieldset>
          <p class="text-xs text-slate-600">Whoever collected pays the partner's share within 7 days, through SafeSplit or directly.</p>
          <button type="submit" class="btn-ink w-full">Mark closed</button>
        </form>`,
    });
    $("[data-net-close]", s.el).addEventListener("submit", (event) => {
      event.preventDefault();
      const total = $("#net-total", s.el).value.trim();
      const body = { stage: "closed", collected_by: $("input[name=collected]:checked", s.el).value };
      if (total) body.commission_total = total;
      patch(d.id, body, "Deal closed · settlement started");
    });
  };
  /** Network deal: unsigned -> "sign first" straight away; already settling -> just close it. */
  const networkClose = (d) => {
    const ss = d.network.safesplit;
    if (ss && ss.agreement_status !== "signed") {
      signFirst({ link: ss.link, say: { en: ss.i_signed
        ? `You signed. ${d.network.partner_name} must sign too before this deal can close.`
        : "Both brokers sign the co-broking agreement with their PIN before the deal can close." } });
      return;
    }
    if (ss && ss.settlement_status) {
      confirmSheet({ title: `Mark ${d.id} closed`, text: `This co-deal already has a settlement (${ss.settlement_status.replace(/_/g, " ")}). Closing the deal changes nothing there.`, yes: "Mark closed" })
        .then((ok) => { if (ok) patch(d.id, { stage: "closed" }, "Deal closed"); });
      return;
    }
    networkClosedSheet(d);
  };
  const closedSheet = (d) => (d.network ? networkClose(d)
    : amountSheet(d, { title: `Mark ${d.id} closed`, field: "commission_earned", button: "Mark closed", stage: "closed", done: "Deal closed. Well done!" }));

  root.addEventListener("click", async (event) => {
    const el = event.target.closest("[data-deal-action]");
    if (!el) return;
    const d = find(el.dataset.id);
    if (!d) return;
    const action = el.dataset.dealAction;
    if (action === "move") moveSheet(d);
    else if (action === "visit") visitSheet(d);
    else if (action === "close") closedSheet(d);
    else if (action === "estimate") {
      if (d.stage === "closed") amountSheet(d, { title: "Commission earned", field: "commission_earned", button: "Save", done: "Saved" });
      else amountSheet(d, { title: "Commission estimate", field: "commission_expected", button: "Save", done: "Estimate saved" });
    } else if (action === "lost") {
      const ok = await confirmSheet({ title: "Mark this deal lost?", text: `${plainName(d.client && d.client.name)} ↔ ${d.listing_id} moves to Lost. You can move it back any time.`, yes: "Mark lost" });
      if (ok) patch(d.id, { stage: "lost" }, "Marked lost");
    }
  });
}

/** "Deals" section for a listing or client page; `deals` null = still loading. */
export function dealsSection(deals, emptyText) {
  const body = deals === null ? '<span class="sk h-28 w-full"></span>'
    : (deals.length ? dealList(deals) : `<p class="text-sm text-slate-600">${esc(emptyText)}</p>`);
  return `
    <section class="deals-sec" aria-labelledby="deals-title">
      <h2 id="deals-title" class="section-title">Deals${deals && deals.length ? ` <span class="count">${deals.length}</span>` : ""}</h2>
      <div class="mt-3">${body}</div>
    </section>`;
}

/** Keep a page's deal list fresh: load now, and again when a WhatsApp send starts a deal. */
export function followDeals({ url, alive, draw }) {
  let deals = null;
  const load = async () => {
    const res = await api(url);
    if (!alive()) return;
    deals = res.ok ? res.data : [];
    draw(deals);
  };
  const onDeals = () => { if (!alive()) { document.removeEventListener("cheeti:deals", onDeals); return; } load(); };
  document.addEventListener("cheeti:deals", onDeals);
  load();
  return {
    get: () => deals,
    set: (deal) => { deals = (deals || []).map((d) => (d.id === deal.id ? deal : d)); draw(deals); },
    stop: () => document.removeEventListener("cheeti:deals", onDeals),
  };
}

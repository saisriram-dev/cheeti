// #/network: Cheeti Network, BLIND co-broking. Three tabs: blind matches for my clients,
// intro requests for my listings (accept with a split, or decline), active co-deals (revealed).

import { api, app, loadNetwork } from "../api.js";
import { rupees } from "../components/deals.js";
import { plainName as plain } from "../lib/format.js";
import { sayText } from "../components/safesplit.js";
import { trustCard } from "../components/trustcard.js";
import { fillRings, scoreRing, statusPill } from "../components/kit.js";
import { $, choiceLabel, confirmSheet, emptyState, errorState, esc, icon, inr, money, sheet, shortDate,
  skeletonCards, storageGet, storageSet, toast } from "../ui.js";

const EXPLAINED_KEY = "cheeti.network.explained.v1";
const TABS = [
  ["for", "For your clients"],
  ["requests", "Requests"],
  ["active", "Co-deals"],
];
const SALE_RATE = 0.01;
let lastTab = null;   // keep the tab while moving around the app (not across brokers)
document.addEventListener("cheeti:me", () => { lastTab = null; });


/** "₹28k–30k" / "₹65–70 L". */
const bandOf = (x) => x.rent_band || x.price_band || "";

function bhkText(bhk) {
  const list = Array.isArray(bhk) ? bhk : [bhk];
  return list.filter((b) => b !== null && b !== undefined).map((b) => `${b}BHK`).join(" / ");
}

/** The blind cover: a blurred stand-in "photo", a lock, the score. Nothing real is behind the blur. */
function blindCover({ top = "", score = null, lock = "Hidden until you both agree", open = false }) {
  return `
    <div class="blind${open ? " is-open" : ""}">
      ${top ? `<p class="blind-for">${top}</p>` : ""}
      <span class="blind-lock">${icon(open ? "check" : "lock", "w-3.5 h-3.5")}${esc(lock)}</span>
      <span class="blind-lines" aria-hidden="true"><i></i><i></i><i></i></span>
      ${score !== null ? scoreRing(score) : ""}
    </div>`;
}

function chips(items) {
  return items.filter(Boolean).map((t) => `<span class="tag tag-paper">${esc(t)}</span>`).join("");
}

/** The one-time "how it works" sheet. */
export function explainer() {
  storageSet(EXPLAINED_KEY, "1");
  sheet({
    title: "How Cheeti Network works",
    body: `
      <ol class="net-steps">
        <li><b>You share a listing blind.</b> Other brokers see only BHK, area and a ₹ band. Never your owner, address, exact rent or your name.</li>
        <li><b>A broker with a matching client asks for an intro.</b> You see their client blind too: what they want, not who they are.</li>
        <li><b>You both agree on the split.</b> The asking broker proposes one; you accept it, counter or decline, and they can counter back. Only when you both agree do you see each other: name, city, WhatsApp, the flat and the client. A deal lands in both pipelines.</li>
      </ol>
      <p class="text-sm text-slate-600 mt-3">Everything is private by default. Cheeti fee, only when a network deal closes: 10% of your share on Free, 7% on Pro, 5% on Team.</p>
      <button type="button" class="btn-ink w-full mt-4" data-sheet-close autofocus>Got it</button>`,
  });
}

/** Pick my share of the commission. Resolves a number (10-90) or null if closed. */
function splitSheet({ title, mine, yes, note, differ = false }) {
  return new Promise((resolve) => {
    let done = false;
    const s = sheet({
      title,
      body: `
        <label for="sheet-split" class="text-sm font-semibold">Your share of the commission</label>
        <input id="sheet-split" type="range" class="net-range mt-2" min="10" max="90" step="5" value="${esc(mine)}" aria-describedby="sheet-split-out" autofocus>
        <p id="sheet-split-out" class="net-offer-split" aria-live="polite">${esc(`You ${mine}% · They ${100 - mine}%`)}</p>
        <p class="text-sm text-slate-600 mt-2">${esc(note)}</p>
        <div class="mt-4 grid grid-cols-2 gap-2">
          <button type="button" class="btn-outline" data-sheet-close>Cancel</button>
          <button type="button" class="btn-ink" data-split-yes ${differ ? "disabled" : ""}>${esc(yes)}</button>
        </div>`,
      onClose: () => { if (!done) resolve(null); },
    });
    const range = s.el.querySelector("#sheet-split");
    const btn = s.el.querySelector("[data-split-yes]");
    range.addEventListener("input", () => {
      const v = Number(range.value);
      s.el.querySelector("#sheet-split-out").textContent = `You ${v}% · They ${100 - v}%`;
      if (differ) btn.disabled = v === mine;
    });
    btn.addEventListener("click", () => { done = true; resolve(Number(range.value)); s.close(); });
  });
}

// ------------------------------------------------------------------ cards

/** "You 60% · They 40%". */
const splitLine = (mine) => `You ${mine}% · They ${100 - mine}%`;

function oppAction(o) {
  const off = o.offer;
  if (!off) {
    return `<button type="button" class="btn-ink w-full" data-action="request" data-opp="${esc(o.opp_id)}">${icon("network", "w-4 h-4")} Request intro</button>`;
  }
  if (o.status === "countered") {
    return `
      <div class="net-offer net-offer-you" role="status">
        <p class="eyebrow">Their counter offer · your move</p>
        <p class="net-offer-split">${esc(splitLine(off.mine))}</p>
        <p class="text-xs text-slate-600 mt-1">Nothing is shared until you both agree.</p>
      </div>
      <div class="mt-2 grid grid-cols-2 gap-2">
        <button type="button" class="btn-outline" data-action="client-counter" data-intro="${esc(off.intro_id)}" data-mine="${esc(off.mine)}">Counter</button>
        <button type="button" class="btn-ink" data-action="client-agree" data-intro="${esc(off.intro_id)}">${icon("check", "w-4 h-4")} Agree</button>
      </div>
      <button type="button" class="btn-outline btn-sm w-full mt-2" data-action="withdraw" data-intro="${esc(off.intro_id)}">Walk away</button>`;
  }
  if (o.status === "requested") {
    return `
      <div class="net-offer" role="status">
        <p class="eyebrow">You offered · waiting for them</p>
        <p class="net-offer-split">${esc(splitLine(off.mine))}</p>
      </div>
      <button type="button" class="btn-outline btn-sm w-full mt-2" data-action="withdraw" data-intro="${esc(off.intro_id)}">Walk away</button>`;
  }
  if (o.status === "withdrawn") return `<p class="text-sm text-slate-600">You walked away. Nothing was shared.</p>`;
  if (o.status === "cancelled") return `<p class="text-sm text-slate-600">This flat left the network before they answered. Nothing was shared.</p>`;
  return `<p class="text-sm text-slate-600">The other broker said no this time. Nothing was shared.</p>`;
}

/** The other broker's trust for the card, always: the F18 card, or one built from the older
 *  chip fields (trust_band, settled_count) so a request never reaches Accept without it. */
export function trustOf(x) {
  if (x && x.trust) return x.trust;
  return {
    level: (x && x.trust_band) || "New on Cheeti", score: null, is_new: !(x && x.settled_count),
    reasons: [`${Number((x && x.settled_count) || 0)} co-deals settled`, "Score explained after the first settled co-deal"],
  };
}

function oppCard(o) {
  const who = plain(o.my_client.first_name);
  return `
    <li class="net-card${o.status === "countered" ? " net-card-you" : ""}">
      ${blindCover({ top: `For <a href="#/clients/${esc(o.my_client.id)}">${esc(o.my_client.first_name)}</a>`, score: o.score })}
      <p class="net-line">${esc(bhkText(o.bhk))} · ${esc(o.locality || "Area?")} · <span class="font-num">${esc(bandOf(o))}</span></p>
      <div class="net-trust" data-trust-card>${trustCard(trustOf(o), { title: "Listing broker's trust" })}</div>
      <div class="mt-2 flex flex-wrap gap-1.5">${chips([o.deal === "sale" ? "For sale" : "For rent", choiceLabel("furnishing", o.furnishing),
        choiceLabel("parking", o.parking), choiceLabel("tenant", o.tenant), o.available_from ? `From ${shortDate(o.available_from)}` : ""])}</div>
      <ul class="net-reasons mt-2">${(o.reasons || []).map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
      <p class="net-hidden mt-2">${icon("lock", "w-3.5 h-3.5 flex-none")}<span>Exact amount, address, owner and broker stay hidden until you both agree.</span></p>
      <div class="mt-3">${oppAction(o)}</div>
      ${o.status ? "" : `<p class="text-xs text-slate-600 mt-2">They see ${esc(who)} blind: what ${esc(who)} wants, never the name or number.</p>`}
    </li>`;
}

function commissionFor(listing, pct) {
  const value = listing.deal === "sale" ? listing.price * SALE_RATE : listing.rent;
  return value ? Math.round(value * pct / 100) : null;
}

/** Listing side: "You 60% · They 40% · you ≈ ₹17,400". */
function splitText(listing, mine) {
  const est = commissionFor(listing, mine);
  return `${splitLine(mine)}${est ? ` · you ≈ ${rupees(est)}` : ""}`;
}

/** The main button follows the slider: their split -> Accept, anything else -> Counter. */
function decideButton(r, mine) {
  const same = mine === r.offer.mine;
  return same
    ? `<button type="button" class="btn-ink" data-action="accept" data-intro="${esc(r.intro_id)}">${icon("check", "w-4 h-4")} Accept ${esc(mine)}/${esc(100 - mine)}</button>`
    : `<button type="button" class="btn-ink" data-action="counter" data-intro="${esc(r.intro_id)}">Counter ${esc(mine)}/${esc(100 - mine)}</button>`;
}

function requestCard(r) {
  const L = r.listing;
  const c = r.client;
  const want = [
    `${bhkText(c.bhk)} ${c.deal === "sale" ? "to buy" : "to rent"}`,
    c.areas.length ? c.areas.join(", ") : "any area",
    c.budget_band ? `budget ${c.budget_band}` : "budget not said",
    c.parking ? choiceLabel("parking", c.parking) : "",
    c.tenant ? choiceLabel("tenant", c.tenant) : "",
    c.move_in ? `move-in ${shortDate(c.move_in)}` : "",
  ].filter(Boolean);
  const mine = r.offer.mine;
  const myMove = r.offer.waiting_on === "you";
  const decide = myMove ? `
      <div class="net-offer net-offer-you mt-3" role="status">
        <p class="eyebrow">${r.offer.rounds > 1 ? "Their counter offer" : "Their offer"} · your move</p>
        <p class="net-offer-split">${esc(splitText(L, mine))}</p>
      </div>
      <div class="mt-3">
        <label for="split-${esc(r.intro_id)}" class="text-sm font-semibold">Your share · slide to counter</label>
        <input id="split-${esc(r.intro_id)}" type="range" class="net-range mt-2" min="10" max="90" step="5" value="${esc(mine)}"
          data-split="${esc(r.intro_id)}" aria-describedby="split-out-${esc(r.intro_id)}">
        <p id="split-out-${esc(r.intro_id)}" class="text-sm font-semibold mt-1" aria-live="polite" data-split-out="${esc(r.intro_id)}">${esc(splitText(L, mine))}</p>
      </div>
      <div class="mt-3 grid grid-cols-2 gap-2">
        <button type="button" class="btn-outline" data-action="decline" data-intro="${esc(r.intro_id)}">Decline</button>
        <span class="contents" data-decide="${esc(r.intro_id)}">${decideButton(r, mine)}</span>
      </div>
      <p class="text-xs text-slate-600 mt-2">Nothing is shared until you both agree on the split.</p>`
    : `
      <div class="net-offer mt-3" role="status">
        <p class="eyebrow">You countered · waiting for them</p>
        <p class="net-offer-split">${esc(splitText(L, mine))}</p>
      </div>`;
  return `
    <li class="net-card${myMove ? " net-card-you" : ""}">
      ${blindCover({ top: "A broker has a client for", score: c.score, lock: "Client + broker hidden" })}
      <p class="net-line"><a href="#/listings/${esc(L.id)}" class="underline-offset-2 hover:underline"><span class="id-tag">${esc(L.id)}</span> ${esc(L.locality || "")} ${esc(L.bhk ? `${L.bhk}BHK` : "")}${L.rent ? ` ₹${esc(inr(L.rent))}` : (L.price ? ` ₹${esc(money(L.price))}` : "")}</a></p>
      <p class="text-sm mt-2"><b>Their client wants:</b> ${esc(want.join(" · "))}</p>
      <p class="net-hidden mt-2">${icon("lock", "w-3.5 h-3.5 flex-none")}<span>No name, number or broker until you both agree. They don't see your owner or exact address either.</span></p>
      <div class="net-trust" data-trust-card>${trustCard(trustOf(r), { title: "Requesting broker's trust" })}</div>
      ${decide}
    </li>`;

}

function partnerBlock(p) {
  const chat = p.whatsapp_url
    ? `<a href="${esc(p.whatsapp_url)}" target="_blank" rel="noopener" class="btn-ink btn-sm">${icon("chat", "w-4 h-4")} Chat on WhatsApp</a>`
    : `<span class="text-sm text-slate-600">${esc(p.phone_note || "No number")}</span>`;
  return `
    <div class="net-partner">
      <div class="min-w-0"><p class="font-semibold">${esc(p.name)}</p><p class="text-xs text-slate-600">${esc(p.city || "")}${p.phone_masked ? ` · <span class="font-num">${esc(p.phone_masked)}</span>` : ""}</p></div>
      ${chat}
    </div>`;
}

const SS_LABEL = { due: "Settlement due", overdue: "Settlement overdue", awaiting_payment: "Waiting for payment", held: "Money in SafeSplit",
  released: "Released", settled_direct: "Settled directly", disputed: "Disputed · money frozen" };

/** SafeSplit state on a co-deal card. */
function safeSplitLine(a) {
  const s = a.safesplit;
  if (!s) return "";
  const text = s.settlement_status ? SS_LABEL[s.settlement_status] || s.settlement_status
    : (s.agreement_status === "signed" ? "Agreement signed by both · Deal Lock on" : (s.i_signed ? "You signed · waiting for your partner" : "Sign the co-broking agreement with your PIN"));
  const status = s.settlement_status || (s.agreement_status === "signed" ? "signed" : "draft");
  return `<p class="mt-3 flex flex-wrap items-center gap-1.5">${statusPill(status, text)}</p>`;
}

function safeSplitButton(a) {
  const s = a.safesplit;
  if (s && s.agreement_status === "draft" && !s.i_signed) return "Sign agreement";
  return "Open co-deal";
}

function activeCard(a) {
  const L = a.listing;
  const c = a.client;
  const flat = [L.title || `${L.locality} ${L.bhk}BHK`, L.area_sqft ? `${L.area_sqft} sq ft` : "",
    L.floor !== null && L.floor !== undefined ? `floor ${L.floor}` : "", choiceLabel("furnishing", L.furnishing),
    L.deposit ? `deposit ₹${inr(L.deposit)}` : "", L.notes || ""].filter(Boolean).join(" · ");
  const person = a.side === "client" ? plain(c.name) : plain(c.first_name);
  const want = [`${bhkText(c.bhk)}`, (c.localities || []).join(", "), c.budget ? `budget ₹${inr(c.budget)}` : "",
    c.move_in ? `move-in ${shortDate(c.move_in)}` : ""].filter(Boolean).join(" · ");
  return `
    <li class="net-card">
      ${blindCover({ top: `Co-deal ${esc(a.intro_id)} · ${a.side === "client" ? "your client · their flat" : "their client · your flat"}`, lock: "Revealed · split agreed by both", open: true })}
      ${partnerBlock(a.partner)}
      <p class="text-sm mt-3"><b>Flat:</b> ${esc(flat)}</p>
      <p class="text-sm mt-1"><b>Client:</b> ${esc(person)} — ${esc(want)}</p>
      <p class="text-sm mt-2"><b>Split agreed by both:</b> you ${esc(a.split.mine)}% · them ${esc(a.split.theirs)}%${a.commission_expected ? ` · you ≈ <b class="font-num">${esc(rupees(a.commission_expected))}</b>` : ""}</p>
      ${a.fee ? `<p class="text-sm font-semibold mt-2 font-num">${esc(a.fee.line)}</p>` : ""}
      <p class="net-fee mt-2">${esc(a.fee_note)}</p>
      ${safeSplitLine(a)}
      <div class="mt-3 flex flex-wrap gap-2">
        <a href="#/network/deal/${esc(a.intro_id)}" class="btn-ink btn-sm">${icon("shield", "w-4 h-4")} ${esc(safeSplitButton(a))}</a>
        ${a.deal ? `<a href="#/deals" class="btn-outline btn-sm">${icon("deals", "w-4 h-4")} Deal ${esc(a.deal.id)} in Deals</a>` : ""}
      </div>
    </li>`;
}

// ------------------------------------------------------------------ page

const EMPTY = {
  for: () => emptyState({ eyebrow: "No blind matches yet", say: "When another broker shares a flat that fits one of your clients, it shows up here.",
    sub: "Add your clients so Cheeti can find matches for them.", href: "#/clients", label: "See my clients", art: "network" }),
  requests: () => emptyState({ eyebrow: "No requests yet", say: "Share a listing blind and brokers with a matching client can ask for an intro.",
    sub: "Open a listing and flip “Share blind to Cheeti Network”.", href: "#/listings", label: "Pick a listing to share", art: "network" }),
  active: () => emptyState({ eyebrow: "No co-deals yet", say: "An accepted intro becomes a co-deal: both brokers see each other and earn together.",
    action: "tab-for", label: "See matches for my clients", art: "network" }),
};

export default {
  title: "Network",
  back: "#/more",
  async render({ root, alive }) {
    const data = { for: null, requests: null, active: null };
    let tab = lastTab || ((app.network && app.network.incoming_requests) ? "requests" : "for");
    let busy = false;
    let loading = false;
    let seen = "";

    // what needs me: new + countered matches, requests waiting on me, all co-deals
    const NEEDS = { for: (x) => !x.status || x.status === "countered", requests: (x) => x.offer.waiting_on === "you", active: () => true };
    const count = (name) => (data[name] ? data[name].filter(NEEDS[name]).length : null);

    const tabsHTML = () => TABS.map(([name, label]) => {
      const n = count(name);
      return `<button type="button" role="tab" id="net-tab-${name}" aria-controls="net-panel" aria-selected="${name === tab}" tabindex="${name === tab ? 0 : -1}" data-tab="${name}">
        ${esc(label)}${n ? ` <span class="net-count">${esc(n)}</span>` : ""}</button>`;
    }).join("");

    const panelHTML = () => {
      const list = data[tab];
      if (!list) return `<div class="grid gap-3">${skeletonCards(2, "h-48")}</div>`;
      if (!list.length) return EMPTY[tab]();
      const card = { for: oppCard, requests: requestCard, active: activeCard }[tab];
      return `<ul class="net-list${animate ? " stagger" : ""}">${list.map(card).join("")}</ul>`;
    };

    let animate = true;   // cards fade up when a tab opens, not on every background refresh
    const paint = () => {
      $("[data-tabs]", root).innerHTML = tabsHTML();
      $("#net-panel", root).setAttribute("aria-labelledby", `net-tab-${tab}`);
      $("#net-panel", root).innerHTML = panelHTML();
      fillRings($("#net-panel", root));
      if (data[tab]) animate = false;
    };

    root.innerHTML = `
      <div class="max-w-2xl mx-auto stack">
        <div>
          <div class="flex items-center justify-between gap-3">
            <h1 class="page-title" tabindex="-1" data-page-title>Cheeti <em>network</em></h1>
            <button type="button" class="btn-outline btn-sm" data-action="explain">How it works</button>
          </div>
          <p class="page-sub">Co-broke with other brokers without showing your inventory. Blind until both say yes.</p>
        </div>
        <div data-paused></div>
        <div data-trust-filter></div>
        <div class="seg seg-3" role="tablist" aria-label="Network" data-tabs></div>
        <div id="net-panel" role="tabpanel" tabindex="0" aria-live="polite"></div>
      </div>`;

    const load = async () => {
      loading = true;
      try { await fetchAll(); } finally { loading = false; }
    };

    const fetchAll = async () => {
      paint();
      const [opps, reqs, act] = await Promise.all([
        api("/api/network/opportunities"), api("/api/network/requests"), api("/api/network/active")]);
      if (!alive()) return;
      const failed = [opps, reqs, act].find((r) => !r.ok);
      if (failed) {
        $("#net-panel", root).innerHTML = errorState(failed.error, { title: "Couldn't load the network" });
        return;
      }
      data.for = opps.data;
      data.requests = reqs.data;
      data.active = act.data;
      paint();
      api("/api/trust/me").then((t) => {   // SafeSplit: an overdue settlement pauses MY requests
        const box = $("[data-paused]", root);
        if (!alive() || !box || !t.ok) return;
        const p = t.data.paused;
        box.innerHTML = p ? `<p class="ss-paused" role="alert">${icon("lock", "w-5 h-5 flex-none")} ${sayText(p.say)} <a href="#/network/deal/${esc(p.intro_id)}" class="underline">Settle now</a></p>` : "";
      });
      api("/api/trust/filter").then((f) => {   // F18: say when the trust filter hides new requests
        const box = $("[data-trust-filter]", root);
        if (!alive() || !box || !f.ok) return;
        const floor = f.data.min_trust;
        box.innerHTML = floor ? `<p class="text-xs text-slate-600">${icon("shield", "w-3.5 h-3.5 inline-block align-[-2px]")} Showing new matches and requests only from brokers with trust ${esc(floor)}+ (new brokers still show). <a href="#/settings" class="underline">Change</a></p>` : "";
      });
      await loadNetwork();
      seen = JSON.stringify(app.network);
    };

    const setTab = (name, focus = false) => {
      animate = name !== tab;
      tab = name;
      lastTab = name;
      paint();
      if (focus) { const el = $(`[data-tab="${name}"]`, root); if (el) el.focus(); }
    };

    const guarded = async (fn) => {
      if (busy) { toast("Still working on the last one…"); return; }
      busy = true;
      try { await fn(); } finally { busy = false; }
    };

    /** POST and refresh; `done` is the toast. Returns the response. */
    const send = async (url, body, done) => {
      const res = await api(url, { method: "POST", body });
      if (!alive()) return res;
      if (!res.ok) { toast(res.error); return res; }
      if (done) toast(typeof done === "function" ? done(res.data) : done);
      await load();
      return res;
    };
    const revealed = (data) => `Split agreed by both · you can now see ${data.partner.name}. Deal added.`;

    const request = (el) => guarded(async () => {
      const mine = await splitSheet({ title: "Request intro", mine: 50, yes: "Send request",
        note: "Propose how you'd split the commission. They can accept, counter or decline. Nothing is shared until you both agree." });
      if (mine === null || !alive()) return;
      await send("/api/network/request", { opp_id: el.dataset.opp, split_client_pct: mine },
        `Intro requested at ${mine}/${100 - mine}. You'll hear back here.`);
    });

    const clientCounter = (el) => guarded(async () => {
      const mine = await splitSheet({ title: "Counter offer", mine: Number(el.dataset.mine), yes: "Send counter", differ: true,
        note: "Your share of the commission. They answer next; nothing is shared until you both agree." });
      if (mine === null || !alive()) return;
      await send(`/api/network/intros/${encodeURIComponent(el.dataset.intro)}/counter`, { split_client_pct: mine },
        `Counter sent: you ${mine}% · them ${100 - mine}%.`);
    });

    const clientAgree = (el) => guarded(async () => {
      const res = await send(`/api/network/intros/${encodeURIComponent(el.dataset.intro)}/agree`, {}, revealed);
      if (res.ok) setTab("active");
    });

    const withdraw = (el) => guarded(async () => {
      const ok = await confirmSheet({ title: "Walk away?", text: "The request closes. Nothing about you or your client is shared.", yes: "Walk away", danger: true });
      if (!ok) return;
      await send(`/api/network/intros/${encodeURIComponent(el.dataset.intro)}/withdraw`, {}, "You walked away. Nothing was shared.");
    });

    const decide = (el, action) => guarded(async () => {
      const id = el.dataset.intro;
      const item = (data.requests || []).find((r) => r.intro_id === id);
      if (!item) return;
      const url = `/api/network/requests/${encodeURIComponent(id)}/${action}`;
      if (action === "decline") {
        const ok = await confirmSheet({ title: "Decline this intro?", text: "Nothing about your listing or you is shared. The other broker only sees that you said no.", yes: "Decline", danger: true });
        if (ok) await send(url, {}, "Declined. Nothing was shared.");
        return;
      }
      const range = $(`[data-split="${id}"]`, root);
      const mine = range ? Number(range.value) : item.offer.mine;
      if (action === "counter") {
        await send(url, { split_client_pct: 100 - mine }, `Counter sent: you ${mine}% · them ${100 - mine}%. Waiting for them.`);
        return;
      }
      const res = await send(url, {}, revealed);
      if (res.ok) setTab("active");
    });

    root.addEventListener("click", (event) => {
      const t = event.target.closest("[data-tab]");
      if (t) { setTab(t.dataset.tab); return; }
      const el = event.target.closest("[data-action]");
      if (!el) return;
      const action = el.dataset.action;
      if (action === "request") request(el);
      else if (["accept", "counter", "decline"].includes(action)) decide(el, action);
      else if (action === "client-counter") clientCounter(el);
      else if (action === "client-agree") clientAgree(el);
      else if (action === "withdraw") withdraw(el);
      else if (action === "explain") explainer();
      else if (action === "tab-for") setTab("for", true);
      else if (action === "retry") load();
    });
    root.addEventListener("keydown", (event) => {
      const t = event.target.closest("[data-tab]");
      if (!t || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      const names = TABS.map((x) => x[0]);
      const step = event.key === "ArrowRight" ? 1 : -1;
      setTab(names[(names.indexOf(tab) + step + names.length) % names.length], true);
    });
    root.addEventListener("input", (event) => {
      const range = event.target.closest("[data-split]");
      if (!range) return;
      const id = range.dataset.split;
      const item = (data.requests || []).find((r) => r.intro_id === id);
      const out = $(`[data-split-out="${id}"]`, root);
      const slot = $(`[data-decide="${id}"]`, root);
      if (!item) return;
      if (out) out.textContent = splitText(item.listing, Number(range.value));
      if (slot) slot.innerHTML = decideButton(item, Number(range.value));
    });

    if (!storageGet(EXPLAINED_KEY)) explainer();
    await load();
    const onNet = () => { if (alive() && !busy && !loading) load(); };
    const changed = () => { const now = JSON.stringify(app.network); if (now !== seen) { seen = now; onNet(); } };
    document.addEventListener("cheeti:network", changed);
    return () => document.removeEventListener("cheeti:network", changed);
  },
};

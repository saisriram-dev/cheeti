// #/update: Update by voice: "Kondapur 2BHK rented out", "L06 available again", "L02 rent 29 thousand",
// and deals (F08): "Priya visit tomorrow 11 am", "Priya deal closed", "Rahul not interested".

import { api } from "../api.js";
import { bindDeals, dealList } from "../components/deals.js";
import { bindMiniMic, miniMicHTML } from "../components/mic.js";
import { progress, progressLine } from "../lib/progress.js";
import { trustCard } from "../components/trustcard.js";
import { $, display, errorState, esc, freshnessChips, icon, inr, money, toast } from "../ui.js";
import { say } from "../voice.js";

const HEAD = {
  closed: (L, out) => `✓ Marked ${L && L.deal === "sale" ? "sold" : "rented"}${out && out.safesplit && out.safesplit.settlement ? " · settlement due" : ""}`,
  reopened: () => "✓ Available again",
  amended: (L, out) => ((out.changes || []).length ? "✓ Updated" : "Nothing changed"),
  ask: (L, out) => (out.kind === "deal" ? "Which one?" : "Which listing?"),
  deal_visit: () => "✓ Visit booked",
  deal_closed: () => "✓ Deal closed",
  deal_lost: () => "Marked lost",
  ask_closed_to: () => "Who took it?",
  sign_first: () => "Sign the agreement first",
  direct_recorded: () => "✓ Payment recorded",
  trust_card: (L, out) => (out.trust ? `Trust: ${out.trust.level}` : "No open intro"),
  not_found: () => "Couldn't find it",
};
const EXAMPLES = ["Kondapur 2BHK rented out", "L06 available again", "L02 rent 29 thousand",
  "Priya visit tomorrow 11 am", "Priya ki deal ho gayi", "Rahul vaddu annadu", "I paid my partner 14500", "trust enta?"];
const SAY_KEY = { "te-en": "te", "hi-en": "hi", "kn-en": "kn", en: "en" };

function title(L) {
  if (!L) return "";
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const price = amount ? (sale ? ` ₹${money(amount)}` : ` ₹${inr(amount)}`) : "";
  return `${L.locality || "Area?"}${L.bhk ? ` ${L.bhk}BHK` : ""}${price}`;
}

function changeRow(c) {
  const show = (v) => (v === null || v === undefined ? "not said" : display(c.field, v));
  return `<li class="text-sm"><span class="text-slate-600">${esc(c.label)}:</span> <s class="text-slate-500">${esc(show(c.old))}</s> → <b>${esc(show(c.new))}</b></li>`;
}

/** What Cheeti says: in the language the broker spoke first, English below it. */
function spokenHTML(out) {
  const spoken = out.say || {};
  const own = out.language && out.language !== "en" ? spoken[SAY_KEY[out.language]] : spoken.te;
  return `<p class="mt-3 text-sm text-slate-700">${esc(spoken.en || "")}</p>
      ${own && own !== spoken.en ? `<p class="mt-1 text-sm italic text-slate-600">“${esc(own)}”</p>` : ""}`;
}

/** What SafeSplit did on a close: a settlement with the partner, or partners told it went elsewhere. */
function safeSplitHTML(out) {
  const ss = out.safesplit;
  if (!ss) return "";
  const s = ss.settlement;
  if (s && s.created !== false && s.partner_share_paise) {
    const share = `₹${inr(Math.round(s.partner_share_paise / 100))}`;
    return `<div class="ss-result mt-3" role="status">
        <p class="eyebrow">Cheeti SafeSplit · ${esc(s.settlement_id)}</p>
        <p class="font-semibold mt-1">Rented to ${esc(String(s.client_first_name || "the partner's client"))} (${esc(s.partner_name || "partner")}'s client). Their share <span class="font-num">${esc(share)}</span> is due within 7 days.</p>
        <p class="text-xs text-slate-600 mt-1">${esc(s.partner_name || "Your partner")} was told. Pay into SafeSplit or record a direct payment.</p>
        <a href="#/network/deal/${esc(s.intro_id)}" class="btn-ink btn-sm mt-3">Open the co-deal</a>
      </div>`;
  }
  if (s && s.created === false) {
    return `<p class="ss-result mt-3" role="status">This co-deal already has settlement ${esc(s.settlement_id)}. Nothing new was created. <a href="#/network/deal/${esc(s.intro_id)}" class="underline">Open it</a></p>`;
  }
  if ((ss.elsewhere || []).length) {
    return `<p class="ss-result mt-3" role="status">Your network partner${ss.elsewhere.length > 1 ? "s were" : " was"} told it went to another client. They can challenge within 7 days; otherwise nothing is owed.</p>`;
  }
  if ((ss.reopened || []).length) {
    return `<p class="ss-result mt-3" role="status">SafeSplit: the open settlement was cancelled and both brokers were told.</p>`;
  }
  return "";
}

function resultHTML(out) {
  const L = out.listing;
  const head = (HEAD[out.action] || HEAD.not_found)(L, out);
  const changes = out.changes || [];
  const options = out.options || [];
  return `
    <article class="card card-pad">
      <p class="eyebrow">What changed</p>
      <h2 class="font-display text-[1.8rem] font-extrabold leading-none tracking-tight mt-1">${esc(head)}</h2>
      ${L ? `<p class="mt-2 text-sm flex flex-wrap items-center gap-1.5"><a href="#/listings/${esc(L.id)}" class="font-semibold underline underline-offset-2">${esc(L.id)}</a> ${esc(title(L))} ${freshnessChips(L)}</p>` : ""}
      ${changes.length ? `<ul class="mt-3 space-y-1">${changes.map(changeRow).join("")}</ul>` : ""}
      ${out.deal ? `<div class="mt-3">${dealList([out.deal])}</div>` : ""}
      ${safeSplitHTML(out)}
      ${out.action === "trust_card" && out.trust ? trustCard(out.trust, { title: "The other broker on your open intro" }) : ""}
      ${spokenHTML(out)}
      ${out.action === "trust_card" ? `<a href="#/network" class="btn-ink mt-3">Open the Network</a>` : ""}
      ${out.action === "ask_closed_to" ? `<div class="mt-3 grid gap-2">${options.map((o, i) => `<button type="button" class="${o.closed_to === "partner_client" ? "btn-ink" : "btn-outline"}" data-action="who" data-i="${i}">${esc(o.label)}</button>`).join("")}</div>`
        : (options.length ? `<div class="mt-3 flex flex-wrap gap-2">${options.map((o) => `<button type="button" class="btn-outline" data-action="pick" data-id="${esc(o.id)}"><b>${esc(o.id)}</b> <span class="font-normal">${esc(o.title)}</span></button>`).join("")}</div>` : "")}
      ${out.link || (out.settlement && out.settlement.intro_id) ? `<a href="${esc(out.link || `#/network/deal/${out.settlement.intro_id}`)}" class="btn-ink mt-3">Open the co-deal</a>` : ""}
      <div class="mt-4 flex flex-wrap gap-2">
        <button type="button" class="btn-outline" data-action="hear" aria-label="Hear what changed">${icon("speaker", "w-4 h-4")} <span>Hear it</span></button>
        ${L ? `<a href="#/listings/${esc(L.id)}" class="btn-ink">Open ${esc(L.id)}</a>` : ""}
      </div>
    </article>`;
}

export default {
  title: "Update by voice",
  back: "#/home",
  render({ root, alive }) {
    let last = "";
    let result = null;
    let retry = null;
    let busy = false;
    root.innerHTML = `
      <h1 class="page-title" tabindex="-1" data-page-title>Update by <em>voice</em></h1>
      <p class="page-sub">Rented, sold, back on the market, new rent: just say it.</p>
      <div class="grid-2 mt-4">
        <section class="card card-pad">
          <form data-update>
            <label for="update-input" class="text-sm text-slate-700">What changed?</label>
            <div class="input-row mt-2">
              <textarea id="update-input" rows="2" class="field flex-1 min-w-0" placeholder="Kondapur 2BHK rented out"></textarea>
              ${miniMicHTML("Speak an inventory update")}
            </div>
            <button type="submit" class="btn-ink w-full mt-3">Update</button>
          </form>
          <p class="eyebrow mt-5">Try</p>
          <div class="samples">${EXAMPLES.map((e) => `<button type="button" class="sample-chip" data-example="${esc(e)}">${esc(e)}</button>`).join("")}</div>
        </section>
        <div data-out aria-live="polite"></div>
      </div>`;
    const out = $("[data-out]", root);
    const input = $("#update-input", root);

    const run = async (text, alt = null) => {
      if (busy) { toast("Still working on the last one…"); return; }
      busy = true;
      retry = () => run(text, alt);
      last = text;
      out.innerHTML = progressLine("") + '<div class="card card-pad" aria-busy="true" aria-label="Updating your listings"><span class="sk h-8 w-2/3"></span><span class="sk h-4 w-full mt-3"></span><span class="sk h-4 w-4/5 mt-2"></span></div>';
      const line = $("[data-progress]", out);
      const stop = progress((words) => { line.textContent = words; }, "update");
      let res = await api("/api/command", { method: "POST", body: { text, inline_question: true } });
      if (res.ok && res.data.action === "not_found" && alt && alt !== text) {
        const second = await api("/api/command", { method: "POST", body: { text: alt, inline_question: true } });
        if (second.ok && second.data.action !== "not_found") { res = second; last = alt; }
      }
      stop();
      busy = false;
      if (!alive()) return;
      if (!res.ok) { out.innerHTML = errorState(res.error); return; }
      result = res.data;
      out.innerHTML = resultHTML(result);
      const changed = ["closed", "reopened"].includes(result.action) || (result.action === "amended" && (result.changes || []).length);
      if (changed) toast(HEAD[result.action](result.listing, result).replace("✓ ", ""));
      if (result.action === "trust_card") speak(result);   // F18: Cheeti says the Trust card out loud
    };

    /** Speak a reply in the broker's language (then English), as "Hear it" does. */
    const speak = (res, label = null) => {
      const s = res.say || {};
      const lang = res.language || "te-en";
      say(lang === "en" ? null : s.te, s.en, { hi: lang === "hi-en" ? s.hi : null, kn: lang === "kn-en" ? s.kn : null,
        onState: label ? (on) => { label.textContent = on ? "Stop" : "Hear it"; } : null });
    };

    /** Answer "who took it?" with a button (or say "Priya ki"). */
    const answer = async (o) => {
      if (busy || !o) return;
      busy = true;
      const res = await api("/api/command", { method: "POST", body: { text: last, closed_to: o.closed_to, intro_id: o.intro_id } });
      busy = false;
      if (!alive()) return;
      if (!res.ok) { toast(res.error); return; }
      result = res.data;
      out.innerHTML = resultHTML(result);
      toast(HEAD[result.action] ? HEAD[result.action](result.listing, result).replace("✓ ", "") : "Updated");
    };

    bindDeals(out, {
      find: (id) => (result && result.deal && result.deal.id === id ? result.deal : null),
      changed: (deal) => { result = { ...result, deal }; out.innerHTML = resultHTML(result); },
    });

    const mic = $('[data-action="mini-mic"]', root);
    mic.addEventListener("click", bindMiniMic(mic, input, {
      onText: (text, original) => run(text, original),
      onError: (message) => { retry = null; out.innerHTML = errorState(message, { title: "Didn't catch that" }); },
    }));
    root.addEventListener("submit", (event) => {
      event.preventDefault();
      const text = input.value.trim();
      if (!text) { toast("Type an update first, e.g. Kondapur 2BHK rented out"); input.focus(); return; }
      run(text);
    });
    root.addEventListener("click", (event) => {
      const ex = event.target.closest("[data-example]");
      if (ex) { input.value = ex.dataset.example; run(ex.dataset.example); return; }
      const el = event.target.closest("[data-action]");
      if (!el) return;
      const action = el.dataset.action;
      if (action === "retry" && retry) retry();
      else if (action === "pick") run(`${el.dataset.id} ${last}`);
      else if (action === "who" && result) answer(result.options[Number(el.dataset.i)]);
      else if (action === "hear" && result) {
        speak(result, $("span", el));
      }
    });
  },
};

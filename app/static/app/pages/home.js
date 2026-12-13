// #/home: the "Today" dashboard. Date + greeting + plan chip, the money card (pipeline, earned,
// in SafeSplit), the big mic (speak a listing) + Talk mode, Today (brief + what needs you),
// network matches and quick actions.

import { api, app, loadBilling, loadNetwork, loadSamples, shortName } from "../api.js";
import { whenText } from "../components/deals.js";
import { countTo, listRow } from "../components/kit.js";
import { homeLines, sayText } from "../components/safesplit.js";
import { bigMicHTML, bindBigMic } from "../components/mic.js";
import { progress } from "../lib/progress.js";
import { $, esc, icon, sheet, closeSheet, toast } from "../ui.js";
import { VOICE_ERRORS, say, sendNote } from "../voice.js";

function greeting(me) {
  const lang = (me && me.language) || "te-en";
  if (lang === "te-en") return "Namaskaram";
  if (lang === "hi-en") return "Namaste";
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : (h < 17 ? "Good afternoon" : "Good evening");
}

function briefChips(s) {
  return [
    `<span class="tag tag-saffron">${esc(s.active)} active</span>`,
    `<span class="tag tag-paper">${esc(s.new_today)} new today</span>`,
    s.stale ? `<span class="tag tag-amber">${esc(s.stale)} stale — still free?</span>` : "",
    s.closed ? `<span class="tag tag-closed">${esc(s.closed)} closed</span>` : "",
    s.visits_today ? `<span class="tag tag-saffron">${esc(s.visits_today)} visit${s.visits_today === 1 ? "" : "s"} today</span>` : "",
  ].join("");
}

const plainName = (name) => String(name || "Client").replace(/\s*\((sample|demo)\)/i, "").trim();
const rupeeText = (n) => `₹${Math.round(Number(n) || 0).toLocaleString("en-IN")}`;

/** "Saturday, 12 December" in the phone's own clock. */
function dateText() {
  return new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
}

/** One deal row of Today: who, which flat, and when / since when. */
function moneyRow(d, right) {
  const who = `${plainName(d.client && d.client.name)} ↔ ${d.listing_id}`;
  return listRow({ href: "#/deals", ico: "deals", tone: "deal", title: who, sub: (d.listing && d.listing.title) || "", end: esc(right) });
}

function moneyLists(m) {
  const needs = m.needs_reply || [];
  const today = m.today || [];
  const since = (d) => {
    const hit = [...(d.history || [])].reverse().find((h) => h.to === "sent");
    const days = hit ? Math.floor((Date.now() - new Date(hit.at).getTime()) / 86400000) : 0;
    return days >= 2 ? `sent ${days} days ago` : "sent yesterday";
  };
  return `
    <p class="today-group">Needs your reply · ${needs.length}</p>
    ${needs.length ? `<ul class="today-list">${needs.map((d) => moneyRow(d, since(d))).join("")}</ul>` : '<p class="today-none">All caught up.</p>'}
    <p class="today-group">Booked for today · ${today.length}</p>
    ${today.length ? `<ul class="today-list">${today.map((d) => moneyRow(d, whenText(d.next_action_at).replace(/^Today\s*/, "") || "today")).join("")}</ul>` : '<p class="today-none">Nothing booked for today.</p>'}`;
}

/** "Pro trial · 9 days left" / "Free · 12/30 voice notes" / "Pro": a small chip to #/plans. */
async function paintPlanChip(root, alive) {
  const res = await loadBilling();
  const chip = $("[data-plan-chip]", root);
  if (!alive() || !res.ok || !chip) return;
  const { plan, usage } = res.data;
  let text = plan.label;
  if (plan.trial && plan.trial_days_left !== null) text = `${plan.label} · ${plan.trial_days_left} day${plan.trial_days_left === 1 ? "" : "s"} left`;
  else if (plan.plan === "free" && usage.voice_note) text = `Free · ${usage.voice_note.used}/${usage.voice_note.limit} voice notes`;
  chip.textContent = text;
  chip.setAttribute("aria-label", `Your plan: ${text}. Open plan and billing`);
  chip.classList.toggle("is-free", plan.plan === "free");
  chip.hidden = false;
}

function sampleChip(s) {
  const tag = { en: "EN", "hi-en": "HI-EN", "kn-en": "KN-EN" }[s.language] || "TE-EN";
  return `<button type="button" class="sample-chip" data-sample="${esc(s.id)}" title="${esc(s.title)}"><span class="tag">${tag}</span><span>${esc(s.title)}</span>${s.audio_url ? icon("speaker", "w-3.5 h-3.5 flex-none opacity-70") : ""}</button>`;
}

export default {
  title: "Home",
  async render({ root, go, alive }) {
    const me = app.me;
    let busy = false;
    root.innerHTML = `
      <div class="stack">
        <header class="home-head">
          <div class="min-w-0">
            <p class="home-date">${esc(dateText())}</p>
            <h1 class="hello" tabindex="-1" data-page-title>${esc(greeting(me))}, <em>${esc(shortName(me))}</em></h1>
            <p class="page-sub">${esc((me && me.city) || "Hyderabad")} · ${me && me.counts ? `${esc(me.counts.listings)} listings · ${esc(me.counts.clients)} clients` : "your inventory, by voice"}</p>
          </div>
          <div class="home-chip-slot"><a href="#/plans" class="plan-chip" data-plan-chip hidden></a></div>
        </header>
        <div class="home-grid">
          <div class="home-col">
            <section class="card card-pad hero-card money-card" aria-labelledby="money-title">
              <div class="flex items-center justify-between gap-2">
                <div><p class="eyebrow">Your business</p><h2 id="money-title" class="card-title">Your <em>money</em></h2></div>
                <a href="#/deals" class="btn-outline btn-sm">All deals</a>
              </div>
              <div class="money-figs" aria-live="polite">
                <div><p class="money-fig" data-pipe><span class="sk h-7 w-20"></span></p><p class="money-label">In pipeline</p></div>
                <div><p class="money-fig" data-earned><span class="sk h-7 w-20"></span></p><p class="money-label">Earned this month</p></div>
                <div><p class="money-fig" data-held><span class="sk h-7 w-20"></span></p><p class="money-label">In SafeSplit</p></div>
              </div>
            </section>
            <section class="card mic-card" aria-label="Speak a listing">
              ${bigMicHTML()}
              <div class="row-btns mt-4">
                <button type="button" class="btn-outline btn-sm" data-action="type">${icon("note", "w-4 h-4")} Type it instead</button>
                <button type="button" class="btn-ink btn-sm" data-action="talk">${icon("talk", "w-4 h-4")} Talk mode</button>
                <a href="#/long" class="btn-outline btn-sm" data-long-link>${icon("mic", "w-4 h-4")} Long recording (up to 5 min)</a>
              </div>
              <div class="samples justify-center" data-samples aria-label="Try a sample"><span class="sk h-11 w-40"></span><span class="sk h-11 w-40"></span></div>
            </section>
          </div>
          <div class="home-col">
            <section class="card today-card" aria-labelledby="brief-title">
              <div class="brief-card">
                <div class="today-top">
                  <button type="button" class="play-btn" data-action="brief" aria-pressed="false" aria-label="Play today's brief">${icon("play", "w-6 h-6")}</button>
                  <div class="min-w-0">
                    <h2 id="brief-title" class="card-title">Today's <em>brief</em></h2>
                    <p class="page-sub muted !mt-1">What's new, what's stale, who to call.</p>
                  </div>
                </div>
                <div class="today-stats flex flex-wrap gap-1.5" data-brief-stats aria-live="polite"><span class="sk h-6 w-24"></span><span class="sk h-6 w-24"></span></div>
                <p class="brief-text" data-brief-text hidden></p>
              </div>
              <div data-ss-home aria-live="polite" hidden></div>
              <div data-money-lists aria-live="polite"><p class="today-group">Needs your reply</p><div class="p-4"><span class="sk h-12 w-full"></span></div></div>
            </section>
            <a href="#/network" class="card card-pad net-home" data-net-home hidden></a>
            <nav class="quick" aria-label="Quick actions">
              <a href="#/ask"><span class="q-ico">${icon("ask", "w-5 h-5")}</span>Ask inventory<span class="q-sub">Find a flat for a client</span></a>
              <a href="#/inbox"><span class="q-ico">${icon("inbox", "w-5 h-5")}</span>Group inbox<span class="q-sub">Clean a WhatsApp group</span></a>
              <a href="#/update"><span class="q-ico">${icon("bolt", "w-5 h-5")}</span>Update by voice<span class="q-sub">“Kondapur 2BHK rented”</span></a>
            </nav>
          </div>
        </div>
      </div>`;

    paintPlanChip(root, alive);

    const mic = bindBigMic(root, {
      onText: (text) => makeListing(() => api("/api/text", { method: "POST", body: { text, kind: "listing", source: "speech" } }), "voice note", "text"),
      onBlob: (blob, name) => makeListing(() => sendNote(blob, name, "listing"), "voice note", "note"),
      onError: (message) => toast(message),
    });

    /** Run a listing request, then open the new listing. Words under the mic show each step at once. */
    async function makeListing(request, via, steps = "text") {
      if (busy) { toast("Still working on the last one…"); return; }
      busy = true;
      const stop = progress(mic.setWorking, steps);
      const res = await request();
      stop();
      busy = false;
      if (!alive()) return;
      mic.setWorking("");
      if (!res.ok) { toast(res.error || VOICE_ERRORS.empty); return; }
      const r = res.data;
      if (r.kind === "requirement") { app.ask = r; go("#/ask"); return; }
      app.results.set(r.id, { ...r, via });
      toast("Listing saved");
      go(`#/listings/${encodeURIComponent(r.id)}`);
    }

    function typeSheet() {
      const s = sheet({
        title: "Type a listing",
        body: `<form data-type-form>
            <label for="type-text" class="sr-only">What the owner said</label>
            <textarea id="type-text" rows="4" class="field" autofocus placeholder="Kondapur lo 2BHK, rent 28 thousand, deposit 2 months, car parking, family only"></textarea>
            <button type="submit" class="btn-ink w-full mt-3">Make the listing</button>
          </form>`,
      });
      $("[data-type-form]", s.el).addEventListener("submit", (event) => {
        event.preventDefault();
        const text = $("#type-text", s.el).value.trim();
        if (!text) { toast("Type what the owner said first"); return; }
        closeSheet();
        makeListing(() => api("/api/text", { method: "POST", body: { text, kind: "listing" } }), "typed note");
      });
    }

    async function runSample(id) {
      const sample = (app.samples || []).find((x) => x.id === id);
      if (sample && sample.kind === "requirement") {
        const res = await api(`/api/samples/${encodeURIComponent(id)}/run`, { method: "POST" });
        if (!alive()) return;
        if (!res.ok) { toast(res.error); return; }
        app.ask = res.data;
        go("#/ask");
        return;
      }
      makeListing(() => api(`/api/samples/${encodeURIComponent(id)}/run`, { method: "POST" }), "voice note");
    }

    let brief = null;
    async function loadBrief() {
      const res = await api("/api/brief");
      if (!alive()) return;
      const box = $("[data-brief-stats]", root);
      if (!res.ok) {
        box.innerHTML = '<button type="button" class="btn-ghost btn-sm" data-action="brief-retry">Couldn\'t load the brief · Retry</button>';
        return;
      }
      brief = res.data;
      box.innerHTML = briefChips(brief.stats || {});
    }

    async function loadMoney() {
      const res = await api("/api/money");
      if (!alive()) return;
      const lists = $("[data-money-lists]", root);
      if (!res.ok) {
        $("[data-pipe]", root).textContent = "—";
        $("[data-earned]", root).textContent = "—";
        lists.innerHTML = '<div class="p-4"><button type="button" class="btn-outline btn-sm" data-action="money-retry">Couldn\'t load your money · Retry</button></div>';
        return;
      }
      countTo($("[data-pipe]", root), res.data.pipeline_expected, rupeeText);
      countTo($("[data-earned]", root), res.data.earned_this_month, rupeeText);
      lists.innerHTML = moneyLists(res.data);
    }

    function playBrief(btn) {
      if (!brief) { toast("The brief is still loading"); return; }
      const text = $("[data-brief-text]", root);
      const lang = (app.me && app.me.language) || "te-en";
      const hi = lang === "hi-en" ? brief.text_hi : null;
      text.textContent = hi || (lang === "te-en" ? brief.text_te : "") || brief.text_en || "";
      text.hidden = false;
      say(lang === "en" ? null : brief.text_te, brief.text_en, {
        hi,
        onState: (on) => {
          btn.setAttribute("aria-pressed", String(on));
          btn.setAttribute("aria-label", on ? "Stop the brief" : "Play today's brief");
          btn.innerHTML = icon(on ? "stop" : "play", "w-6 h-6");
        },
      });
    }

    root.addEventListener("click", (event) => {
      const sample = event.target.closest("[data-sample]");
      if (sample) { runSample(sample.dataset.sample); return; }
      const el = event.target.closest("[data-action]");
      if (!el) return;
      const action = el.dataset.action;
      if (action === "big-mic") { if (busy) toast("Still working on the last one…"); else mic.toggle(); }
      else if (action === "type") typeSheet();
      else if (action === "talk") go("#/talk");
      else if (action === "brief") playBrief(el);
      else if (action === "brief-retry") loadBrief();
      else if (action === "money-retry") loadMoney();
    });

    let heldShown = null;
    /** "In SafeSplit": my net share held by the payment company (network summary, polled). */
    const drawHeld = () => {
      const el = $("[data-held]", root);
      const net = app.network;
      if (!el || !net) return;
      const rupees = Math.round(Number(net.held_paise || 0) / 100);
      if (rupees === heldShown) return;
      heldShown = rupees;
      countTo(el, rupees, rupeeText);
    };
    const drawNet = () => {
      const box = $("[data-net-home]", root);
      const net = app.network || {};
      const n = Number(net.opportunities || 0);
      const counters = Number(net.counter_offers || 0);
      drawHeld();
      if (!box) return;
      box.hidden = !n && !counters;
      const head = counters ? `${counters} counter offer${counters === 1 ? "" : "s"} to answer` : `${n} network match${n === 1 ? "" : "es"} for your clients`;
      const sub = counters ? "Another broker answered your split · agree, counter or walk away" : "Shared blind by other brokers · request an intro";
      box.innerHTML = n || counters ? `<span class="q-ico">${icon("network", "w-5 h-5")}</span>
        <span class="min-w-0 flex-1"><b class="block">${esc(head)}</b>
        <span class="block text-sm text-slate-600">${esc(sub)}</span></span>
        <span class="net-blur" aria-hidden="true"><i></i><i></i></span>${icon("chev", "w-5 h-5 flex-none text-slate-500")}` : "";
    };
    /** SafeSplit cards: "Money in SafeSplit: ₹13,020 releases in 2 days", "Settlement due". */
    const drawSafeSplit = async () => {
      const res = await api("/api/trust/me");
      const box = $("[data-ss-home]", root);
      if (!alive() || !box || !res.ok) return;
      const lines = homeLines(res.data).slice(0, 3);
      const paused = res.data.paused;
      box.hidden = !lines.length && !paused;
      box.innerHTML = (paused ? `<div class="p-3"><p class="ss-paused" role="alert">${icon("lock", "w-5 h-5 flex-none")} ${sayText(paused.say)}</p></div>` : "")
        + (lines.length ? `<p class="today-group">SafeSplit · ${lines.length}</p><ul class="today-list">${lines.map((l) => listRow({
          href: l.href, ico: l.tone === "held" ? "shield" : "rupee", tone: l.tone, title: l.head, sub: l.sub })).join("")}</ul>` : "");
    };
    const onNet = () => { if (alive()) { drawNet(); drawSafeSplit(); } else document.removeEventListener("cheeti:network", onNet); };
    document.addEventListener("cheeti:network", onNet);
    drawNet();
    drawSafeSplit();
    loadNetwork();
    loadBrief();
    loadMoney();
    const samples = await loadSamples();
    if (!alive()) return;
    $("[data-samples]", root).innerHTML = samples.length
      ? `<p class="w-full text-xs text-slate-600 mt-2">No mic handy? Try a sample:</p>${samples.map(sampleChip).join("")}`
      : "";
  },
};

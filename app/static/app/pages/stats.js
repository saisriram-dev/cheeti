// #/stats: proof numbers from real rows on this server. A missing value shows "—", never a guess.

import { api } from "../api.js";
import { paise } from "../components/safesplit.js";
import { esc, errorState, icon, ms, skeletonCards } from "../ui.js";

const DASH = "—";
const LANG = { "te-en": "Telugu-English", "hi-en": "Hindi-English", en: "English", "kn-en": "Kannada-English" };
const SOURCE = { voice: "Voice notes", talk: "Talk mode", text: "Typed / browser voice", sample: "Samples", whatsapp: "WhatsApp import", inbox: "WhatsApp import" };
const PLAN = { free: "Free", pro: "Pro", team: "Team" };

const value = (v, fmt = (x) => x) => (v === null || v === undefined ? DASH : esc(fmt(v)));

function tile(label, v, sub = "") {
  return `<div class="stat-tile"><p class="stat-label">${esc(label)}</p><p class="stat-value font-num">${v}</p>${sub ? `<p class="stat-sub">${sub}</p>` : ""}</div>`;
}

/** "Telugu-English 12" rows with a bar, biggest first. */
function bars(counts, names) {
  const entries = Object.entries(counts || {});
  if (!entries.length) return `<p class="text-sm text-slate-600">${DASH} No runs yet. Speak a listing on Home and it shows here.</p>`;
  const top = Math.max(...entries.map(([, n]) => n));
  return `<ul class="stat-bars">${entries.map(([k, n]) => `
    <li><span class="stat-bar-label">${esc(names[k] || k)}</span>
      <span class="stat-bar" aria-hidden="true"><span style="width:${Math.max(4, Math.round((100 * n) / top))}%"></span></span>
      <span class="font-num stat-bar-n">${esc(n)}</span></li>`).join("")}</ul>`;
}

function runsCard(r) {
  return `
    <section class="card card-pad" aria-labelledby="st-voice">
      <h2 id="st-voice" class="card-title">Voice <em>to card</em></h2>
      <div class="stat-grid mt-3">
        ${tile("Voice notes processed", value(r.voice_notes))}
        ${tile("Median voice → card", value(r.median_ms, ms))}
        ${tile("p90 voice → card", value(r.p90_ms, ms))}
        ${tile("Speech cost", value(r.speech_cost_paise, paise), esc(r.cost_note))}
      </div>
      <h3 class="eyebrow mt-5">Runs by language</h3>
      <div class="mt-2">${bars(r.by_language, LANG)}</div>
      <h3 class="eyebrow mt-5">Runs by source · ${value(r.total)} in all</h3>
      <div class="mt-2">${bars(r.by_source, SOURCE)}</div>
    </section>`;
}

function accuracyCard(a) {
  return `
    <section class="card card-pad" aria-labelledby="st-acc">
      <h2 id="st-acc" class="card-title">Field <em>accuracy</em></h2>
      <p class="text-sm text-slate-600 mt-1">From <code>eval/run_eval.py</code>${a.run_on ? ` · run on <span class="font-num">${esc(a.run_on)}</span>` : ` · ${DASH} no results file`}</p>
      <div class="stat-grid mt-3">
        ${a.splits.map((s) => tile(s.label, value(s.pct, (p) => `${p}%`), s.rows ? `${esc(s.rows)} notes` : "no notes yet")).join("")}
      </div>
    </section>`;
}

function plansCard(p) {
  const brokers = Object.entries(p.brokers || {});
  return `
    <section class="card card-pad" aria-labelledby="st-plans">
      <h2 id="st-plans" class="card-title">Plans <em>+ billing</em></h2>
      <div class="stat-grid mt-3">
        ${brokers.length ? brokers.map(([k, n]) => tile(`${PLAN[k] || k} brokers`, value(n))).join("") : tile("Brokers", DASH)}
        ${tile("Plan revenue", value(p.revenue_paise.sandbox, paise), '<span class="tag tag-amber">sandbox</span> no real money moved')}
        ${p.revenue_paise.razorpay ? tile("Plan revenue", value(p.revenue_paise.razorpay, paise), "Razorpay test mode") : ""}
      </div>
    </section>`;
}

function safesplitCard(s) {
  const l = s.ledger;
  const chain = !l.chains
    ? `<p class="ss-chain" role="status">${DASH} No co-deals yet, so nothing to verify.</p>`
    : `<p class="ss-chain ${l.verified ? "is-ok" : "is-bad"}" role="status">${l.verified ? `${icon("check", "w-4 h-4")} Chain verified ✓` : "Chain broken"} · <span class="font-num">${esc(l.chains)}</span> co-deal${l.chains === 1 ? "" : "s"} · <span class="font-num">${esc(l.rows)}</span> records</p>`;
  return `
    <section class="card card-pad" aria-labelledby="st-ss">
      <h2 id="st-ss" class="card-title">Safe<em>Split</em></h2>
      <div class="stat-grid mt-3">
        ${tile("Held now", value(s.held_paise, paise))}
        ${tile("Released", value(s.released_paise, paise))}
        ${tile("Settled in cash", value(s.cash_paise, paise))}
      </div>
      <div class="mt-4">${chain}</div>
      <p class="text-xs text-slate-600 mt-2">Payments go through a licensed payment company (sandbox without keys). Cheeti's own bank never holds money; with Razorpay the fee sits in Cheeti's Razorpay merchant account.</p>
    </section>`;
}

export default {
  title: "Stats",
  back: "#/more",
  async render({ root, alive }) {
    const paint = async () => {
      root.innerHTML = `
        <div class="max-w-3xl mx-auto stack">
          <div>
            <h1 class="page-title" tabindex="-1" data-page-title>Proof, <em>in numbers</em></h1>
            <p class="page-sub">Every number is counted from real rows on this Cheeti server. "${DASH}" means no data yet.</p>
          </div>
          <div class="stack" data-stats aria-busy="true">${skeletonCards(4, "h-40")}</div>
        </div>`;
      const res = await api("/api/stats");
      if (!alive()) return;
      const box = root.querySelector("[data-stats]");
      box.removeAttribute("aria-busy");
      if (!res.ok) { box.innerHTML = errorState(res.error, { title: "Couldn't load the stats" }); return; }
      const d = res.data;
      box.innerHTML = runsCard(d.runs) + accuracyCard(d.accuracy) + plansCard(d.plans) + safesplitCard(d.safesplit);
    };
    root.addEventListener("click", (event) => { if (event.target.closest('[data-action="retry"]')) paint(); });
    await paint();
  },
};

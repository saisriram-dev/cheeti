// #/trust: Trust & payments. My trust score (ring + band), settled count, what's open,
// disputes, history, and the evidence pack viewer ("Chain verified ✓").

import { plainName as plain } from "../lib/format.js";
import { api, loadNetwork } from "../api.js";
import { day, evidenceSheet, paise, sayText, statusTag } from "../components/safesplit.js";
import { trustCard } from "../components/trustcard.js";
import { emptyState, errorState, esc, icon, skeletonCards } from "../ui.js";

const R = 52;
const CIRC = 2 * Math.PI * R;

function ring(score, band) {
  const tone = { Trusted: "ring-good", New: "ring-mid", Low: "ring-low" }[band] || "ring-mid";
  const off = CIRC * (1 - Math.max(0, Math.min(100, score)) / 100);
  return `
    <svg viewBox="0 0 120 120" class="ss-ring ${tone}" role="img" aria-label="Trust score ${score} of 100, ${band}">
      <circle cx="60" cy="60" r="${R}" class="ss-ring-bg"/>
      <circle cx="60" cy="60" r="${R}" class="ss-ring-fg" stroke-dasharray="${CIRC.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}" transform="rotate(-90 60 60)"/>
      <text x="60" y="66" text-anchor="middle" class="ss-ring-num">${score}</text>
    </svg>`;
}

function row(s) {
  return `
    <li class="net-card">
      <a href="#/network/deal/${esc(s.intro_id)}" class="flex items-start justify-between gap-3">
        <span class="min-w-0"><span class="block font-semibold">${esc(s.title)} · ${esc(plain(s.partner_name))}</span>
          <span class="block text-xs text-slate-600 mt-0.5">${esc(s.id)} · ${esc(s.amount_total)} · ${s.i_collect ? "you collect" : "they collect"}${s.due_at && ["due", "overdue"].includes(s.status) ? ` · due ${esc(day(s.due_at))}` : ""}</span></span>
        <span class="text-right flex-none"><span class="block font-num font-bold">${esc(s.my.net)}</span>${statusTag(s)}</span>
      </a>
      <button type="button" class="btn-ghost btn-sm mt-2" data-evidence="${esc(s.id)}">${icon("shield", "w-4 h-4")} Evidence pack</button>
    </li>`;
}

function list(title, items, empty) {
  return `<section aria-label="${esc(title)}"><h2 class="section-title">${esc(title)}${items.length ? ` <span class="count">${items.length}</span>` : ""}</h2>
    ${items.length ? `<ul class="net-list mt-3">${items.map(row).join("")}</ul>` : `<p class="text-sm text-slate-600 mt-2">${esc(empty)}</p>`}</section>`;
}

export default {
  title: "Trust & payments",
  back: "#/more",
  async render({ root, alive }) {
    root.innerHTML = `<div class="max-w-2xl mx-auto stack">${skeletonCards(1, "h-40")}${skeletonCards(2, "h-24")}</div>`;
    const load = async () => {
      const res = await api("/api/trust/me");
      if (!alive()) return;
      if (!res.ok) { root.innerHTML = errorState(res.error, { title: "Couldn't load Trust & payments" }); return; }
      const m = res.data;
      const open = m.open.filter((s) => s.status !== "disputed");
      root.innerHTML = `
        <div class="max-w-2xl mx-auto stack">
          <div>
            <h1 class="page-title" tabindex="-1" data-page-title>Trust &amp; <em>payments</em></h1>
            <p class="page-sub">Cheeti SafeSplit: signed splits, money held by a licensed payment company, released as agreed.</p>
          </div>
          ${m.paused ? `<p class="ss-paused" role="alert">${icon("lock", "w-5 h-5 flex-none")} ${sayText(m.paused.say)} <a href="#/network/deal/${esc(m.paused.intro_id)}" class="underline">Settle now</a></p>` : ""}
          <section class="card card-pad flex items-center gap-5" aria-label="Your trust score">
            ${ring(m.score, m.band)}
            <div class="min-w-0">
              <p class="font-display text-2xl font-extrabold">${esc(m.level || m.band)}</p>
              <p class="text-sm text-slate-700">${esc(m.settled_count)} settled on time${m.overdue_count ? ` · ${esc(m.overdue_count)} overdue` : ""}${m.disputes_lost ? ` · ${esc(m.disputes_lost)} dispute${m.disputes_lost === 1 ? "" : "s"} lost` : ""}</p>
            </div>
          </section>
          <section aria-label="How other brokers see you">
            <h2 class="section-title">How other brokers see you</h2>
            <p class="text-xs text-slate-600 mt-1">This card shows on your blind cards and intro requests before any reveal. Never your name, number or join date.</p>
            ${trustCard(m.card, { title: "Your trust card" })}
          </section>
          ${m.to_sign.length ? `<section aria-label="To sign"><h2 class="section-title">To sign</h2><div class="grid gap-2 mt-3">${m.to_sign.map((x) => `<a href="#/network/deal/${esc(x.intro_id)}" class="btn-ink">${icon("lock", "w-4 h-4")} Sign co-deal ${esc(x.intro_id)}</a>`).join("")}</div></section>` : ""}
          ${list("Open", open, "Nothing open. When a co-deal closes, its settlement shows here.")}
          ${list("Disputes", m.disputes_open, "No open disputes.")}
          ${list("History", m.history, "Settled co-deals show up here.")}
          ${!m.settlements.length && !m.to_sign.length ? emptyState({ eyebrow: "No co-deals yet", art: "network", say: "Agree a split on the Cheeti Network, sign it, and SafeSplit keeps both of you safe.", href: "#/network", label: "Open the Network" }) : ""}
          <p class="text-xs text-slate-600">Money held now: ${esc(paise(m.settlements.filter((s) => s.status === "held").reduce((t, s) => t + (s.my.net_paise || 0), 0)))} · ${esc((m.payments && m.payments.badge) || "SANDBOX · no real money moves")}.</p>
        </div>`;
    };
    root.addEventListener("click", (event) => {
      const ev = event.target.closest("[data-evidence]");
      if (ev) { evidenceSheet(ev.dataset.evidence); return; }
      if (event.target.closest("[data-action='retry']")) load();
    });
    await load();
    loadNetwork();
  },
};

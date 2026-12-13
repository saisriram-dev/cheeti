// #/network/deal/N001: one co-deal with SafeSplit. A 5-step timeline, my net in big numbers,
// the ONE next button for me, and the rest (agreement, pay link, I paid directly, dispute, evidence).

import { plainName as plain } from "../lib/format.js";
import { api } from "../api.js";
import { day, paise, runAction, statusTag, timelineHTML, until } from "../components/safesplit.js";
import { countTo, okCheck, wholeRupees } from "../components/kit.js";
import { errorState, esc, icon, skeletonCards } from "../ui.js";


/** Small grey buttons under the main one (only what makes sense now). */
function moreButtons(c) {
  const s = c.settlement;
  const out = [`<button type="button" class="btn-outline btn-sm" data-act="agreement">${icon("note", "w-4 h-4")} Agreement</button>`];
  if (s && s.status !== "cancelled") {
    const payable = ["due", "overdue"].includes(s.status) || (s.status === "awaiting_payment" && s.method === "safesplit");
    if (s.i_collect && ["due", "overdue"].includes(s.status)) out.push('<button type="button" class="btn-outline btn-sm" data-act="amount">Enter amount</button>');
    if (payable) out.push(`<button type="button" class="btn-outline btn-sm" data-act="share">${icon("share", "w-4 h-4")} Share pay link</button>`);
    if (s.i_collect && payable) out.push('<button type="button" class="btn-outline btn-sm" data-act="direct">I paid directly</button>');
    if (!s.i_collect && s.status === "awaiting_payment" && s.method === "direct") out.push('<button type="button" class="btn-outline btn-sm" data-act="deny">I didn\'t get it</button>');
    if (s.status === "held" && s.cancel_requested) out.push('<button type="button" class="btn-outline btn-sm" data-act="refund">Refund (both PINs)</button>');
    if (["due", "overdue", "awaiting_payment", "held"].includes(s.status)) out.push('<button type="button" class="btn-outline btn-sm" data-act="dispute">Dispute</button>');
    out.push(`<button type="button" class="btn-outline btn-sm" data-act="evidence">${icon("shield", "w-4 h-4")} Evidence</button>`);
  }
  return out.join("");
}

/** "Your next step": the ONE button for me, framed; or what we're waiting for. */
function nextHTML(c) {
  const n = c.next;
  const s = c.settlement;
  if (!n) {
    return s && ["released", "settled_direct"].includes(s.status)
      ? `<section class="card card-pad flex items-center gap-4" aria-label="Done">${okCheck(true)}<div><p class="eyebrow">All done</p><p class="section-title mt-1">${esc(s.status === "released" ? "Released to both brokers" : "Settled directly")}</p></div></section>`
      : "";
  }
  if (n.action === "wait") return `<section class="card card-pad" aria-label="What happens next"><p class="eyebrow">Next</p><p class="ss-wait mt-2" role="status">${esc(n.label)}</p></section>`;
  return `<section class="card card-pad ss-next" aria-label="Your next step">
      <p class="eyebrow">Your next step</p>
      <button type="button" class="btn-solid btn-lg w-full mt-3" data-act="${esc(n.action)}">${esc(n.label)}</button>
      ${n.also ? `<button type="button" class="btn-outline w-full mt-2" data-act="${esc(n.also.action)}">${esc(n.also.label)}</button>` : ""}
    </section>`;
}

function statusLine(c) {
  const s = c.settlement;
  const a = c.agreement;
  const closure = c.closure;
  if (a.status === "draft") return a.i_signed ? "You signed. Waiting for your partner." : "Both brokers PIN-confirm the agreement. Then the 90-day Deal Lock starts.";
  if (!s || s.status === "cancelled") {
    if (closure && closure.state === "elsewhere") {
      return `Closed to ${closure.closed_to === "own_client" ? "the listing broker's own client" : "someone else"}. Challenge by ${day(closure.challenge_until)}, or it ends with nothing owed.`;
    }
    if (closure && closure.state === "ended") return "This co-deal ended: the flat went elsewhere. Nothing is owed.";
    return `Deal Lock on till ${day(a.lock_until)}. If ${plain(c.client_first_name)} takes this or any other flat of ${c.side === "client" ? plain(c.partner_name) : "yours"}, the split applies.`;
  }
  const who = s.i_collect ? "You collect" : `${plain(s.partner_name)} collects`;
  switch (s.status) {
    case "due": return `${who} the commission. Partner's share ${s.partner_share} due by ${day(s.due_at)}.`;
    case "overdue": return s.i_collect ? `Overdue. Settle ${s.partner_share} to unpause your network.` : `Overdue since ${day(s.due_at)}. Their network is paused until they pay.`;
    case "awaiting_payment": return s.method === "direct" ? (s.i_collect ? "Recorded. Waiting for your partner to confirm with PIN." : "Your partner says they paid you directly. Confirm or deny.") : "Payment started. Waiting for the money to arrive.";
    case "held": return `Held by the payment company. Releases ${until(s.release_after)} (${day(s.release_after)}) unless someone disputes${s.they_confirmed ? " · your partner confirmed" : ""}.`;
    case "released": return `Released on ${day(s.released_at)}.`;
    case "settled_direct": return "Settled directly between you. Confirmed with PIN.";
    case "disputed": return "Disputed · the money is frozen until you both agree on a fix.";
    default: return s.status_label;
  }
}

function disputeHTML(s) {
  const d = s && s.dispute;
  if (!d || d.status !== "open") return "";
  const p = s.proposal;
  const proposal = p ? `
      <div class="mt-2" data-proposal>
        <p class="text-sm"><b>${p.by === "you" ? "Your proposal" : "Their proposal"}:</b> total <span class="font-num">${esc(p.total)}</span></p>
        <dl class="bill mt-1">
          <div><dt>You (${esc(p.my_pct)}%)</dt><dd class="font-num">${esc(p.my_share)}</dd></div>
          <div><dt>Partner (${esc(100 - p.my_pct)}%)</dt><dd class="font-num">${esc(p.partner_share)}</dd></div>
        </dl>
      </div>` : '<p class="text-sm mt-2">No proposal yet. Either of you can propose a fix.</p>';
  return `
    <section class="card card-pad" aria-label="Dispute">
      <p class="eyebrow">Dispute ${esc(d.id)} · opened by ${esc(d.opened_by)} · ${esc(d.reason.replace(/_/g, " "))}</p>
      ${d.note ? `<p class="text-sm mt-1">“${esc(d.note)}”</p>` : ""}
      ${proposal}
      <p class="text-xs text-slate-600 mt-2">${esc(d.review_note)}</p>
      ${d.can_agree ? "" : '<button type="button" class="btn-outline btn-sm mt-3" data-act="propose">Propose a fix</button>'}
    </section>`;
}

function pageHTML(c) {
  const a = c.agreement;
  const s = c.settlement;
  return `
    <div class="max-w-xl mx-auto stack">
      <div>
        <p class="eyebrow">Co-deal ${esc(c.intro_id)} · Cheeti SafeSplit</p>
        <h1 class="page-title" tabindex="-1" data-page-title>${esc(c.title)} <em>with ${esc(plain(c.partner_name))}</em></h1>
        <p class="page-sub">${esc(c.side === "client" ? "Your client" : "Their client")} ${esc(plain(c.client_first_name))} · split you ${esc(a.my_split_pct)}% · Cheeti fee ${esc(a.my_fee_pct)}% of your share</p>
      </div>
      <section class="card card-pad hero-card ss-net" aria-label="Your money">
        <p class="eyebrow">${c.net_is_estimate ? "You get about" : "You get"}</p>
        <p class="money-big font-num" data-net>${esc(c.my_net)}</p>
        <div class="mt-2 flex flex-wrap gap-1.5">${s && s.status !== "cancelled" ? statusTag(s) : `<span class="tag ${a.status === "signed" ? "tag-green" : "tag-amber"}">${a.status === "signed" ? "Signed · Deal Lock on" : "Agreement not signed"}</span>`}
          ${s && ["awaiting_payment", "held", "due", "overdue", "released"].includes(s.status) ? `<span class="tag tag-amber">${esc(s.badge || "SANDBOX · no real money moves")}</span>` : ""}</div>
          ${s && s.payout_note ? `<p class="text-xs text-slate-600 mt-2">${esc(s.payout_note)}</p>` : ""}
        <p class="text-sm mt-3 ss-status">${esc(statusLine(c))}</p>
      </section>
      <section class="card card-pad" aria-label="Progress">
        <p class="eyebrow mb-4">SafeSplit · 5 steps</p>
        ${timelineHTML(c.steps)}
      </section>
      ${nextHTML(c)}
      ${disputeHTML(s)}
      <div class="flex flex-wrap gap-2">${moreButtons(c)}</div>
      ${s && s.breakdown && s.breakdown.client_broker ? `
        <section class="card card-pad" aria-label="Split as signed">
          <h2 class="section-title">Split as signed</h2>
          <dl class="bill mt-2">
            <div><dt>Commission</dt><dd class="font-num">${esc(s.amount_total)}</dd></div>
            <div><dt>Your share</dt><dd class="font-num">${esc(paise(s.my.share_paise))}</dd></div>
            <div><dt>Cheeti fee (${esc(s.my.fee_pct)}%)</dt><dd class="font-num">− ${esc(paise(s.my.fee_paise))}</dd></div>
            <div class="bill-total"><dt>You get</dt><dd class="font-num">${esc(s.my.net)}</dd></div>
          </dl>
          <p class="text-xs text-slate-600 mt-2">A licensed payment company handles the money (sandbox without keys) and releases it as you both agreed. Cheeti's own bank never holds it; the Cheeti fee is computed here but not collected on cash or in the sandbox.</p>
        </section>` : ""}
      <p class="text-xs text-slate-600">${c.chain.ok ? `${icon("check", "w-3.5 h-3.5 inline -mt-0.5")} Record chain verified (${esc(c.chain.rows)} entries)` : "Record chain check failed: open Evidence"}</p>
      ${c.deal ? `<a href="#/deals" class="btn-outline btn-sm self-start">${icon("deals", "w-4 h-4")} Deal ${esc(c.deal.id)} in Deals</a>` : ""}
    </div>`;
}

export default {
  title: (route) => `Co-deal ${route.params.id}`,
  back: "#/network",
  async render({ root, params, alive, go }) {
    let busy = false;
    let view = null;
    root.innerHTML = `<div class="max-w-xl mx-auto stack">${skeletonCards(1, "h-40")}${skeletonCards(1, "h-24")}</div>`;
    const load = async () => {
      const res = await api(`/api/trust/codeals/${encodeURIComponent(params.id)}`);
      if (!alive()) return;
      if (!res.ok) { root.innerHTML = errorState(res.error, { title: "Couldn't open this co-deal", extra: '<a href="#/network" class="btn-outline">Back to Network</a>' }); return; }
      const first = !view;
      view = res.data;
      root.innerHTML = pageHTML(view);
      const net = wholeRupees(view.my_net);
      if (first && net) countTo(root.querySelector("[data-net]"), net);   // count up once, not on every refresh
    };
    root.addEventListener("click", async (event) => {
      const el = event.target.closest("[data-act], [data-action='retry']");
      if (!el) return;
      if (el.dataset.action === "retry") { load(); return; }
      if (busy || !view) return;
      busy = true;
      try {
        const changed = await runAction(el.dataset.act, { c: view, s: view.settlement, go });
        if (changed && alive()) await load();
      } finally { busy = false; }
    });
    await load();
    const onNet = () => { if (alive() && !busy) load(); else if (!alive()) document.removeEventListener("cheeti:network", onNet); };
    document.addEventListener("cheeti:network", onNet);
    return () => document.removeEventListener("cheeti:network", onNet);
  },
};

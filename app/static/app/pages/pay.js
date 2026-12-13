// #/pay/CK001 and #/pay/S001: a plain Cheeti page. With Razorpay keys the Pay button opens Razorpay
// Standard Checkout ("Razorpay TEST mode"); without keys it is Cheeti's SANDBOX (no money moves).

import { api, loadBilling, loadMe, loadNetwork } from "../api.js";
import { paise } from "../components/safesplit.js";
import { payWithRazorpay } from "../razorpay.js";
import { $, errorState, esc, icon, skeletonCards, toast } from "../ui.js";
import { okCheck } from "../components/kit.js";

const badgeHTML = (text) => `<p class="sandbox-banner sandbox-big" role="note">${icon("shield", "w-5 h-5 flex-none")} ${esc(text)}</p>`;
const failed = (el, msg, label) => {
  const line = $("[data-msg]");
  if (line) line.textContent = msg;
  el.disabled = false;
  el.textContent = label;
};

function bill(c) {
  return `<dl class="bill">
      <div><dt>Cheeti ${esc(c.label)} · ${c.period === "year" ? "yearly" : "monthly"}${c.coupon ? ` (${esc(c.coupon)})` : ""}</dt><dd class="font-num">${esc(c.amount)}</dd></div>
      <div><dt>GST 18%</dt><dd class="font-num">${esc(c.gst)}</dd></div>
      <div class="bill-total"><dt>Total</dt><dd class="font-num">${esc(c.total)}</dd></div>
    </dl>`;
}

/** #/pay/S001: pay a co-deal's commission into SafeSplit (sandbox). */
async function settlementPay({ root, params, alive, go }) {
  root.innerHTML = `<div class="max-w-xl mx-auto stack"><h1 class="page-title" tabindex="-1" data-page-title>Pay into <em>SafeSplit</em></h1><div data-body>${skeletonCards(1, "h-64")}</div></div>`;
  const body = $("[data-body]", root);
  let busy = false;
  let s = null;
  const load = async () => {
    const res = await api(`/api/trust/settlements/${encodeURIComponent(params.id)}`);
    if (!alive()) return;
    if (!res.ok) { body.innerHTML = errorState(res.error, { extra: '<a href="#/trust" class="btn-outline">Trust &amp; payments</a>' }); return; }
    s = res.data;
    const back = `#/network/deal/${encodeURIComponent(s.intro_id)}`;
    if (["held", "released", "settled_direct"].includes(s.status)) {
      body.innerHTML = `<section class="card card-pad">${okCheck(true)}<p class="eyebrow mt-4">${esc(s.status_label)}</p><p class="guide-say mt-1">${esc(s.amount_total)} is paid.</p><a href="${back}" class="btn-ink mt-5">Back to the co-deal</a></section>`;
      return;
    }
    const b = s.breakdown || {};
    const cb = b.client_broker || {};
    const lb = b.listing_broker || {};
    body.innerHTML = `
      ${badgeHTML(s.badge || s.sandbox_note)}
      <section class="card card-pad mt-4" aria-label="What you pay">
        <p class="text-sm text-slate-700">Commission for the ${esc(s.title)}. Held by a licensed payment company (never Cheeti) and split exactly as you both signed.</p>
        <dl class="bill mt-3">
          <div><dt>Commission</dt><dd class="font-num">${esc(s.amount_total)}</dd></div>
          <div><dt>Client's broker gets</dt><dd class="font-num">${esc(paise(cb.net_paise))}</dd></div>
          <div><dt>Listing's broker gets</dt><dd class="font-num">${esc(paise(lb.net_paise))}</dd></div>
          <div><dt>Cheeti fees</dt><dd class="font-num">${esc(paise(b.cheeti_fee_total_paise))}</dd></div>
          <div class="bill-total"><dt>Total</dt><dd class="font-num">${esc(s.amount_total)}</dd></div>
        </dl>
        <button type="button" class="btn-solid w-full mt-5" data-action="pay">${s.sandbox ? `Pay ${esc(s.amount_total)} (test)` : `Pay ${esc(s.amount_total)} with Razorpay`}</button>
        <p class="text-sm font-semibold mt-2" data-msg role="status" aria-live="polite"></p>
        <a href="${back}" class="btn-outline w-full mt-2">Cancel</a>
        <p class="text-xs text-slate-600 mt-3">Released to both of you 72 hours after payment, at the next check, or sooner when both confirm. Either of you can dispute before that.</p>
      </section>`;
  };
  root.addEventListener("click", async (event) => {
    const el = event.target.closest("[data-action]");
    if (!el) return;
    if (el.dataset.action === "retry") { load(); return; }
    if (el.dataset.action !== "pay" || busy) return;
    busy = true;
    el.disabled = true;
    el.textContent = s && !s.sandbox ? "Opening Razorpay…" : "Paying…";
    let order = s && s.razorpay;
    if (s && (s.method !== "safesplit" || (!s.sandbox && !order))) {   // start (or reuse) the order first
      const start = await api(`/api/trust/settlements/${encodeURIComponent(params.id)}/checkout`, { method: "POST" });
      if (!start.ok) { busy = false; if (alive()) { toast(start.error); load(); } return; }
      order = start.data.razorpay;
    }
    if (order) {   // real Razorpay Checkout (test mode): the server checks the signature
      const out = await payWithRazorpay(order);
      busy = false;
      if (!alive()) return;
      if (!out.ok) { failed(el, out.message, "Retry payment"); return; }
      loadNetwork();
      toast(`${s.amount_total} is in SafeSplit · releases in 72 hours`);
      go(`#/network/deal/${encodeURIComponent(s.intro_id)}`);
      return;
    }
    const res = await api(`/api/trust/settlements/${encodeURIComponent(params.id)}/paid`, { method: "POST" });
    busy = false;
    if (!alive()) return;
    if (!res.ok) { toast(res.error); load(); return; }
    loadNetwork();
    toast(`${res.data.amount_total} is in SafeSplit · releases in 72 hours`);
    go(`#/network/deal/${encodeURIComponent(res.data.intro_id)}`);
  });
  await load();
}

export default {
  title: "Pay",
  async render({ root, params, alive, go }) {
    if (/^S\d+$/i.test(params.id)) { await settlementPay({ root, params, alive, go }); return; }
    root.innerHTML = `<div class="max-w-xl mx-auto stack"><h1 class="page-title" tabindex="-1" data-page-title>Pay <em>${esc(params.id)}</em></h1><div data-body>${skeletonCards(1, "h-64")}</div></div>`;
    const body = $("[data-body]", root);
    let busy = false;

    const load = async () => {
      const res = await api(`/api/billing/checkout/${encodeURIComponent(params.id)}`);
      if (!alive()) return;
      if (!res.ok) { body.innerHTML = errorState(res.error, { extra: '<a href="#/plans" class="btn-outline">See plans</a>' }); return; }
      const c = res.data;
      if (c.status === "paid") {
        body.innerHTML = `<section class="card card-pad">${okCheck(true)}<p class="eyebrow mt-4">Paid</p><p class="guide-say mt-1">This checkout is already paid.</p>${bill(c)}<a href="#/plans" class="btn-ink mt-5">Back to Plan &amp; billing</a></section>`;
        return;
      }
      checkout = c;
      if (!c.sandbox && !c.razorpay) {
        body.innerHTML = `<section class="card card-pad"><p class="guide-say">This checkout can't be paid any more. Start a new one.</p><a href="#/plans" class="btn-ink mt-5">Back to plans</a></section>`;
        return;
      }
      body.innerHTML = `
        ${badgeHTML(c.badge || c.sandbox_note)}
        <section class="card card-pad mt-4" aria-label="What you pay">
          ${bill(c)}
          <button type="button" class="btn-solid w-full mt-5" data-action="pay">${c.sandbox ? `Pay ${esc(c.total)} (test)` : `Pay ${esc(c.total)} with Razorpay`}</button>
          <p class="text-sm font-semibold mt-2" data-msg role="status" aria-live="polite"></p>
          <a href="#/plans" class="btn-outline w-full mt-2">Cancel</a>
          <p class="text-xs text-slate-600 mt-3">${c.sandbox ? "Test payment: no card, no UPI, no bank. No real money moves."
            : "Razorpay TEST mode: use a Razorpay test card or test UPI id. No real money moves."}</p>
        </section>`;
    };
    let checkout = null;

    root.addEventListener("click", async (event) => {
      const el = event.target.closest("[data-action]");
      if (!el) return;
      if (el.dataset.action === "retry") { load(); return; }
      if (el.dataset.action !== "pay" || busy) return;
      busy = true;
      el.disabled = true;
      el.textContent = checkout && checkout.razorpay ? "Opening Razorpay…" : "Paying…";
      if (checkout && checkout.razorpay) {
        const out = await payWithRazorpay(checkout.razorpay);
        busy = false;
        if (!alive()) return;
        if (!out.ok) { failed(el, out.message, "Retry payment"); return; }
        await Promise.all([loadBilling(), loadMe()]);
        toast(`Paid with Razorpay · invoice ${out.data.invoice_id || ""}`, out.data.invoice_url ? { href: out.data.invoice_url, label: "Invoice" } : undefined);
        go("#/plans");
        return;
      }
      const res = await api(`/api/billing/checkout/${encodeURIComponent(params.id)}/confirm`, { method: "POST" });
      busy = false;
      if (!alive()) return;
      if (!res.ok) { toast(res.error); load(); return; }
      await Promise.all([loadBilling(), loadMe()]);
      toast(`You're on ${res.data.plan.label} · invoice ${res.data.invoice_id}`, { href: res.data.invoice_url, label: "Invoice" });
      go("#/plans");
    });

    await load();
  },
};

// #/pay/CK001: Cheeti's own SANDBOX payment page (a plain Cheeti page: no bank or payment-company look).

import { api, loadBilling, loadMe } from "../api.js";
import { $, errorState, esc, icon, skeletonCards, toast } from "../ui.js";

function bill(c) {
  return `<dl class="bill">
      <div><dt>Cheeti ${esc(c.label)} · ${c.period === "year" ? "yearly" : "monthly"}${c.coupon ? ` (${esc(c.coupon)})` : ""}</dt><dd class="font-num">${esc(c.amount)}</dd></div>
      <div><dt>GST 18%</dt><dd class="font-num">${esc(c.gst)}</dd></div>
      <div class="bill-total"><dt>Total</dt><dd class="font-num">${esc(c.total)}</dd></div>
    </dl>`;
}

export default {
  title: "Pay",
  async render({ root, params, alive, go }) {
    root.innerHTML = `<div class="max-w-xl mx-auto stack"><h1 class="page-title" tabindex="-1" data-page-title>Pay <em>${esc(params.id)}</em></h1><div data-body>${skeletonCards(1, "h-64")}</div></div>`;
    const body = $("[data-body]", root);
    let busy = false;

    const load = async () => {
      const res = await api(`/api/billing/checkout/${encodeURIComponent(params.id)}`);
      if (!alive()) return;
      if (!res.ok) { body.innerHTML = errorState(res.error, { extra: '<a href="#/plans" class="btn-outline">See plans</a>' }); return; }
      const c = res.data;
      if (c.status === "paid") {
        body.innerHTML = `<section class="card card-pad"><p class="eyebrow">Paid</p><p class="guide-say mt-1">This checkout is already paid.</p>${bill(c)}<a href="#/plans" class="btn-ink mt-5">Back to Plan &amp; billing</a></section>`;
        return;
      }
      if (!c.sandbox) {
        body.innerHTML = `<section class="card card-pad"><p class="guide-say">Real payments open in the next update.</p><a href="#/plans" class="btn-ink mt-5">Back to plans</a></section>`;
        return;
      }
      body.innerHTML = `
        <p class="sandbox-banner sandbox-big" role="note">${icon("shield", "w-5 h-5 flex-none")} ${esc(c.sandbox_note)}</p>
        <section class="card card-pad mt-4" aria-label="What you pay">
          ${bill(c)}
          <button type="button" class="btn-solid w-full mt-5" data-action="pay">Pay ${esc(c.total)} (test)</button>
          <a href="#/plans" class="btn-outline w-full mt-2">Cancel</a>
          <p class="text-xs text-slate-600 mt-3">Test payment: no card, no UPI, no bank. Cheeti never holds money.</p>
        </section>`;
    };

    root.addEventListener("click", async (event) => {
      const el = event.target.closest("[data-action]");
      if (!el) return;
      if (el.dataset.action === "retry") { load(); return; }
      if (el.dataset.action !== "pay" || busy) return;
      busy = true;
      el.disabled = true;
      el.textContent = "Paying…";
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

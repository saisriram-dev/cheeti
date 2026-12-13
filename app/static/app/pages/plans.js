// #/plans: Free / Pro / Team cards, monthly/yearly, founding coupon, usage meters, checkout, invoices.

import { api, app, loadBilling } from "../api.js";
import { paise, rupees } from "../lib/format.js";
import { $, closeSheet, confirmSheet, errorState, esc, icon, sheet, skeletonCards, toast } from "../ui.js";

const PERIOD_KEY = "cheeti.plans.period";
const METERS = [
  ["voice_note", "Voice notes this month"],
  ["active_listing", "Active listings"],
  ["network_request", "Intro requests this month"],
];



/** Amber from 80%, red at 100%. */
function meterHTML(kind, label, u) {
  if (!u) return "";
  const unlimited = u.limit === null || u.limit === undefined;
  const pct = unlimited ? 0 : Math.min(100, Math.round((u.used / Math.max(1, u.limit)) * 100));
  const state = unlimited ? "" : (pct >= 100 ? " is-full" : (pct >= 80 ? " is-warn" : ""));
  const value = unlimited ? `${u.used} · unlimited` : `${u.used}/${u.limit}`;
  return `<div class="plan-meter-row">
      <p class="plan-meter-label"><span>${esc(label)}</span><b class="font-num">${esc(value)}</b></p>
      <span class="plan-meter${state}" role="meter" aria-label="${esc(label)}" aria-valuemin="0" aria-valuemax="${esc(unlimited ? u.used : u.limit)}" aria-valuenow="${esc(u.used)}"><span style="width:${unlimited ? 0 : pct}%"></span></span>
    </div>`;
}

function currentHTML(b) {
  const p = b.plan;
  let when = "";
  if (p.trial && p.trial_days_left !== null) when = `${p.trial_days_left} day${p.trial_days_left === 1 ? "" : "s"} left in your trial`;
  else if (p.until) when = `${p.cancelled ? "Ends" : "Renews"} on ${String(p.until).slice(0, 10)}`;
  else if (p.member_of) when = "Through your team";
  const guest = app.me && app.me.via_default;
  const canCancel = !guest && p.plan !== "free" && p.until && !p.cancelled && !p.trial && !p.member_of;
  return `
    <section class="card card-pad" aria-label="Your plan">
      <div class="plan-usage">
        <div>
          <p class="eyebrow">Your plan</p>
          <p class="mt-2 flex flex-wrap items-center gap-2"><span class="plan-badge plan-${esc(p.plan)}">${esc(p.label)}</span>${p.coupon === "FOUNDING299" ? '<span class="tag tag-saffron">Founding broker</span>' : ""}</p>
          ${when ? `<p class="text-sm text-slate-600 mt-2">${esc(when)}</p>` : ""}
          ${guest ? '<p class="text-sm text-slate-600 mt-2">Not logged in: the demo broker is always Pro.</p>' : ""}
          <p class="net-fee mt-3">Network fee: ${esc(p.fee_pct)}% of your share, only when a network deal closes.</p>
          ${canCancel ? '<button type="button" class="btn-outline btn-sm mt-3" data-action="cancel">Cancel renewal</button>' : ""}
        </div>
        <div>
          <p class="eyebrow mb-3">This month</p>
          <div class="plan-meters">${METERS.map(([k, label]) => meterHTML(k, label, b.usage[k])).join("")}</div>
        </div>
      </div>
    </section>`;
}

function priceFor(plan, period, coupon) {
  if (coupon && coupon.plan === plan.id && coupon.period === period) return { now: coupon.price, was: plan.price[period] };
  return { now: plan.price[period], was: null };
}

function cardHTML(plan, b, period, coupon) {
  const current = b.plan.plan === plan.id;
  const { now, was } = priceFor(plan, period, coupon);
  const per = period === "year" ? "/year" : "/month";
  let action;
  if (current) action = `<button type="button" class="btn-outline w-full" disabled>${icon("check", "w-4 h-4")} Current plan</button>`;
  else if (plan.id === "free") action = '<p class="text-sm text-slate-600 text-center">Always free. Drop here any time: nothing is deleted.</p>';
  else action = `<button type="button" class="btn-solid w-full" data-upgrade="${esc(plan.id)}">Upgrade to ${esc(plan.label)}</button>`;
  return `
    <article class="card card-pad plan-card${current ? " is-current" : ""}${plan.id === "pro" ? " is-pick" : ""}" aria-label="${esc(plan.label)} plan${current ? ", your current plan" : ""}">
      ${current ? `<span class="plan-flag">${icon("check", "w-3.5 h-3.5")} Your plan</span>` : (plan.id === "pro" ? '<span class="plan-flag is-pick">Most brokers</span>' : "")}
      <div class="flex items-center justify-between gap-2 mt-1">
        <h2 class="card-title">${esc(plan.label)}</h2>
        ${plan.id === "pro" && current ? '<span class="tag tag-saffron">Most brokers</span>' : ""}
      </div>
      <p class="plan-price mt-2"><span class="font-num">${now ? rupees(now) : "₹0"}</span>${now ? `<small>${per} + GST</small>` : ""}</p>
      ${was ? `<p class="text-sm text-slate-600"><s>${rupees(was)}</s> · founding price, locked for life</p>` : ""}
      ${period === "year" && plan.price.year ? '<p class="text-sm font-semibold mt-1">2 months free</p>' : ""}
      <ul class="plan-points mt-3">${plan.points.map((p) => `<li>${icon("check", "w-4 h-4 flex-none")}<span>${esc(p)}</span></li>`).join("")}</ul>
      <div class="mt-4">${action}</div>
    </article>`;
}

function invoicesHTML(list) {
  if (!list.length) return '<p class="text-sm text-slate-600">No invoices yet.</p>';
  return `<ul class="menu">${list.map((i) => `<li><a class="menu-item" href="${esc(i.url)}" target="_blank" rel="noopener">
      <span class="m-ico">${icon("note", "w-5 h-5")}</span><span class="min-w-0"><span class="block">${esc(i.id)}</span><span class="m-sub">${esc(String(i.issued_at).slice(0, 10))} · ${esc(i.total)}</span></span><span class="chev">${icon("chev", "w-5 h-5")}</span></a></li>`).join("")}</ul>`;
}

/** Checkout sheet: price, GST, total -> the payment page. */
async function checkoutSheet(planId, period, code, go) {
  const res = await api("/api/billing/checkout", { method: "POST", body: { plan: planId, period, coupon: code || undefined } });
  if (!res.ok) { toast(res.error); return; }
  const c = res.data;
  sheet({
    title: `Cheeti ${c.label} · ${period === "year" ? "yearly" : "monthly"}`,
    body: `
      <p class="sandbox-banner">${esc(c.badge || c.sandbox_note)}</p>
      <dl class="bill mt-3">
        <div><dt>Plan${c.coupon ? ` (${esc(c.coupon)})` : ""}</dt><dd class="font-num">${esc(paise(c.amount_paise))}</dd></div>
        <div><dt>GST 18%</dt><dd class="font-num">${esc(paise(c.gst_paise))}</dd></div>
        <div class="bill-total"><dt>Total</dt><dd class="font-num">${esc(paise(c.total_paise))}</dd></div>
      </dl>
      <div class="mt-5 grid grid-cols-2 gap-2">
        <button type="button" class="btn-outline" data-sheet-close>Not now</button>
        <a href="${esc(c.pay_url)}" class="btn-ink" autofocus>Continue to pay</a>
      </div>`,
  });
}

export default {
  title: "Plan & billing",
  async render({ root, alive, go }) {
    let period = sessionStorage.getItem(PERIOD_KEY) === "year" ? "year" : "month";
    let code = "";
    let table = null;
    root.innerHTML = `<div class="max-w-5xl mx-auto stack"><h1 class="page-title" tabindex="-1" data-page-title>Plan &amp; <em>billing</em></h1><div data-body>${skeletonCards(3)}</div></div>`;
    const body = $("[data-body]", root);

    const coupon = () => (table && code ? table.coupons.find((c) => c.code === code) : null);

    const paint = () => {
      const b = app.billing;
      const c = coupon();
      body.innerHTML = `
        <div class="stack">
          ${currentHTML(b)}
          <div class="flex items-center justify-between gap-3 flex-wrap">
            <h2 class="section-title">Plans</h2>
            <div class="seg plan-seg" role="tablist" aria-label="Billing period">
              <button type="button" role="tab" aria-selected="${period === "month"}" data-period="month">Monthly</button>
              <button type="button" role="tab" aria-selected="${period === "year"}" data-period="year">Yearly<span class="block text-[11px] font-semibold leading-tight">2 months free</span></button>
            </div>
          </div>
          <div class="plan-grid">${table.plans.map((p) => cardHTML(p, b, period, c)).join("")}</div>
          <form class="card card-pad" data-coupon-form aria-label="Founding broker code">
            <label for="coupon" class="text-sm font-semibold">Founding broker code</label>
            <div class="mt-2 flex gap-2">
              <input id="coupon" class="field flex-1" autocomplete="off" autocapitalize="characters" placeholder="FOUNDING299" value="${esc(code)}" aria-describedby="coupon-note">
              <button type="submit" class="btn-ink btn-sm">Apply</button>
            </div>
            <p id="coupon-note" class="text-sm text-slate-600 mt-2" aria-live="polite">${c ? `${esc(c.label)} — applies to monthly Pro.` : "First 100 brokers: Pro at ₹299/month, locked for life."}</p>
          </form>
          <p class="text-sm text-slate-600">Prices in rupees, plus 18% GST. <b>${esc(b.badge || b.sandbox_note)}.</b> Paid through the payment company; Cheeti's own bank never holds it.</p>
          ${b.plan.plan === "team" ? `<a href="#/team" class="btn-outline">${icon("users", "w-4 h-4")} Open your team</a>` : ""}
          <h2 class="section-title">Invoices</h2>
          ${invoicesHTML(b.invoices)}
        </div>`;
    };

    const load = async () => {
      body.innerHTML = skeletonCards(3);
      const [plans, me] = await Promise.all([api("/api/plans"), loadBilling()]);
      if (!alive()) return;
      if (!plans.ok || !me.ok) { body.innerHTML = errorState((plans.ok ? me : plans).error); return; }
      table = plans.data;
      paint();
    };

    root.addEventListener("click", async (event) => {
      const el = event.target.closest("[data-period], [data-upgrade], [data-action]");
      if (!el) return;
      if (el.dataset.period) {
        period = el.dataset.period;
        sessionStorage.setItem(PERIOD_KEY, period);
        paint();
      } else if (el.dataset.upgrade) {
        const c = coupon();
        const use = c && c.plan === el.dataset.upgrade && c.period === period ? code : "";
        checkoutSheet(el.dataset.upgrade, period, use, go);
      } else if (el.dataset.action === "retry") {
        load();
      } else if (el.dataset.action === "cancel") {
        const ok = await confirmSheet({ title: "Cancel renewal?", text: "Your plan stays on until its end date, then you move to Free. Nothing is deleted.", yes: "Cancel renewal", no: "Keep it", danger: true });
        if (!ok) return;
        const res = await api("/api/billing/cancel", { method: "POST" });
        if (!res.ok) { toast(res.error); return; }
        await loadBilling();
        if (alive()) paint();
        toast("Renewal cancelled");
      }
    });

    root.addEventListener("submit", (event) => {
      if (!event.target.closest("[data-coupon-form]")) return;
      event.preventDefault();
      const typed = $("#coupon", root).value.trim().toUpperCase();
      const found = table.coupons.find((c) => c.code === typed);
      if (!typed) { code = ""; paint(); return; }
      if (!found) { toast("That code isn't valid"); return; }
      code = typed;
      period = found.period;
      paint();
      toast("Founding price applied to monthly Pro");
    });

    closeSheet();
    await load();
  },
};

// #/deals: money at a glance, then deals by stage: chips with counts (phone), columns (desktop).

import { api } from "../api.js";
import { STAGES, STAGE_LABEL, OPEN, bindDeals, countUp, dealCard, rupees } from "../components/deals.js";
import { $, $$, emptyState, errorState, esc, skeletonCards } from "../ui.js";

const view = { stage: "open" };   // phone filter; survives moving between pages

function chip(value, label, n) {
  return `<button type="button" class="fchip" data-stage-f="${esc(value)}" aria-pressed="${view.stage === value}">${esc(label)} <span class="deal-count">${esc(n)}</span></button>`;
}

function fits(d) {
  if (view.stage === "open") return OPEN.includes(d.stage);
  if (view.stage === "all") return true;
  return d.stage === view.stage;
}

export default {
  title: "Deals",
  async render({ root, alive }) {
    let deals = [];
    let money = null;
    root.innerHTML = `
      <div class="page-head">
        <div>
          <h1 class="page-title" tabindex="-1" data-page-title>Your <em>deals</em></h1>
          <p class="page-sub">Every client ↔ flat, and the commission it should bring.</p>
        </div>
      </div>
      <div class="deal-sums mt-4" data-sums aria-live="polite">
        <div class="deal-sum"><p class="eyebrow">₹ in pipeline</p><p class="money-big mt-1" data-pipe><span class="sk h-9 w-28"></span></p></div>
        <div class="deal-sum"><p class="eyebrow">₹ earned this month</p><p class="money-big mt-1" data-earned><span class="sk h-9 w-28"></span></p></div>
      </div>
      <div data-body class="mt-4">${skeletonCards(3, "h-36")}</div>`;
    const body = $("[data-body]", root);

    const draw = () => {
      if (!deals.length) {
        body.innerHTML = emptyState({ eyebrow: "No deals yet", say: "Send a flat to a client on WhatsApp and the deal starts here.", href: "#/listings", label: "Open my listings", art: "deals" });
        return;
      }
      const count = (st) => deals.filter((d) => d.stage === st).length;
      const shown = deals.filter(fits);
      const columns = STAGES.map((st) => {
        const items = deals.filter((d) => d.stage === st);
        return `<section class="deal-col" aria-labelledby="col-${st}">
            <h2 id="col-${st}" class="deal-col-head">${esc(STAGE_LABEL[st])} <span class="deal-count">${items.length}</span></h2>
            ${items.length ? `<ul class="deal-list">${items.map(dealCard).join("")}</ul>` : '<p class="deal-col-empty">Nothing here</p>'}
          </section>`;
      }).join("");
      body.innerHTML = `
        <div class="deal-phone">
          <div class="filters" role="group" aria-label="Deal stages">
            ${chip("open", "Open", deals.filter((d) => OPEN.includes(d.stage)).length)}
            ${STAGES.map((st) => chip(st, STAGE_LABEL[st], count(st))).join("")}
            ${chip("all", "All", deals.length)}
          </div>
          ${shown.length ? `<ul class="deal-list mt-2">${shown.map(dealCard).join("")}</ul>`
            : `<p class="deal-col-empty mt-3">No deal at this stage.</p>`}
        </div>
        <div class="deal-board">${columns}</div>`;
    };

    const sums = () => {
      if (!money) return;
      countUp($("[data-pipe]", root), money.pipeline_expected);
      countUp($("[data-earned]", root), money.earned_this_month);
    };

    const load = async () => {
      body.innerHTML = skeletonCards(3, "h-36");
      const [res, cash] = await Promise.all([api("/api/deals"), api("/api/money")]);
      if (!alive()) return;
      if (!res.ok) { body.innerHTML = errorState(res.error); return; }
      deals = res.data;
      money = cash.ok ? cash.data : null;
      if (!money) { $("[data-pipe]", root).textContent = "—"; $("[data-earned]", root).textContent = "—"; }
      sums();
      draw();
    };

    const refreshMoney = async () => {
      const cash = await api("/api/money");
      if (!alive() || !cash.ok) return;
      const before = money;
      money = cash.data;
      if (!before || before.pipeline_expected !== money.pipeline_expected) $("[data-pipe]", root).textContent = rupees(money.pipeline_expected);
      if (!before || before.earned_this_month !== money.earned_this_month) countUp($("[data-earned]", root), money.earned_this_month);
    };

    bindDeals(root, {
      find: (id) => deals.find((d) => d.id === id),
      changed: (deal) => {
        deals = deals.map((d) => (d.id === deal.id ? deal : d));
        draw();
        refreshMoney();
      },
    });
    root.addEventListener("click", (event) => {
      const f = event.target.closest("[data-stage-f]");
      if (f) {
        view.stage = f.dataset.stageF;
        $$("[data-stage-f]", root).forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.stageF === view.stage)));
        draw();
        return;
      }
      const el = event.target.closest("[data-action]");
      if (el && el.dataset.action === "retry") load();
    });
    await load();
  },
};

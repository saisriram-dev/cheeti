// #/clients/<id>: one client and the broker's listings that fit, with WhatsApp buttons.

import { api, loadMe } from "../api.js";
import { clientNeed } from "../components/cards.js";
import { revealNumber } from "../components/pin.js";
import { bindDeals, dealsSection, followDeals } from "../components/deals.js";
import { matchRow } from "../components/result.js";
import { $, colourFor, confirmSheet, emptyState, errorState, esc, fillBars, icon, initials, skeletonCards, toast } from "../ui.js";

export default {
  title: "Client",
  back: "#/clients",
  async render({ root, params, alive, go }) {
    const id = String(params.id || "");
    let data = null;
    let follow = null;
    const drawDeals = (deals) => {
      const slot = $("[data-deals]", root);
      if (slot) slot.innerHTML = dealsSection(deals, "No deal yet. Send this client a flat on WhatsApp to start one.");
    };
    const load = async () => {
      root.innerHTML = `<div class="stack max-w-3xl mx-auto">${skeletonCards(1, "h-28")}${skeletonCards(2, "h-40")}</div>`;
      const res = await api(`/api/clients/${encodeURIComponent(id)}`);
      if (!alive()) return;
      if (!res.ok) {
        root.innerHTML = res.status === 404
          ? emptyState({ eyebrow: "Not found", say: "This client isn't in your book.", href: "#/clients", label: "See my clients" })
          : errorState(res.error);
        return;
      }
      data = res.data;
      const c = data.client;
      const fake = { kind: "requirement", requirement: c };
      const rows = (data.matches || []).map((m, i) => matchRow(fake, m, i, { clientName: c.name, clientId: c.id })).join("");
      root.innerHTML = `
        <div class="stack max-w-3xl mx-auto">
          <section class="card card-pad">
            <div class="flex items-center gap-4">
              <span class="avatar w-14 h-14 rounded-full flex items-center justify-center text-base font-bold flex-none" style="background:${colourFor(c.name)}" aria-hidden="true">${esc(initials(c.name))}</span>
              <div class="min-w-0">
                <h1 class="page-title !text-[32px]" tabindex="-1" data-page-title>${esc(c.name)}</h1>
                <p class="page-sub">${esc(clientNeed(c))}</p>
                ${c.phone_masked ? `<p class="text-sm mt-1 flex flex-wrap items-center gap-x-2">${icon("lock", "w-3.5 h-3.5 inline")} <span class="font-num" data-number>${esc(c.phone_masked)}</span>
                  <button type="button" class="btn-link reveal-btn" data-action="reveal">Show number</button></p>` : ""}
              </div>
            </div>
          </section>
          <section aria-labelledby="fit-title">
            <h2 id="fit-title" class="section-title">Flats that fit <span class="count">${esc(String((data.matches || []).length))}</span></h2>
            ${rows ? `<ul class="matches">${rows}</ul>` : emptyState({ eyebrow: "No match yet", say: "No listing scores 50+ for this client yet.", href: "#/home", label: "Speak a new listing" })}
          </section>
          <div data-deals>${dealsSection(follow ? follow.get() : null, "")}</div>
          <button type="button" class="btn-link justify-self-start c-brick" data-action="delete">${icon("trash", "w-4 h-4 inline -mt-0.5")} Delete this client</button>
        </div>`;
      fillBars(root);
      if (follow) drawDeals(follow.get());
      else follow = followDeals({ url: `/api/deals?client_id=${encodeURIComponent(id)}`, alive, draw: drawDeals });
    };
    bindDeals(root, { find: (dealId) => (follow && follow.get() || []).find((d) => d.id === dealId), changed: (deal) => follow.set(deal) });

    root.addEventListener("click", async (event) => {
      const el = event.target.closest("[data-action]");
      if (!el) return;
      if (el.dataset.action === "retry") load();
      if (el.dataset.action === "reveal") {
        revealNumber({ url: `/api/clients/${encodeURIComponent(id)}/phone`, el: $("[data-number]", root), button: el, title: "Show client number" });
      }
      if (el.dataset.action === "delete" && data) {
        const ok = await confirmSheet({ title: "Delete this client?", text: `${data.client.name} will be removed from your client book. Listings stay.`, yes: "Delete", danger: true });
        if (!ok) return;
        const res = await api(`/api/clients/${encodeURIComponent(id)}`, { method: "DELETE" });
        if (!res.ok) { toast(res.error); return; }
        toast("Client deleted");
        loadMe();
        go("#/clients");
      }
    });
    await load();
    return () => { if (follow) follow.stop(); };
  },
};

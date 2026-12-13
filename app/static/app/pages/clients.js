// #/clients: the broker's client book + "Add client" (speak or type a requirement).

import { api } from "../api.js";
import { openAddClient } from "../components/addClient.js";
import { clientRow } from "../components/cards.js";
import { $, emptyState, errorState, icon, skeletonCards } from "../ui.js";

export default {
  title: "Clients",
  async render({ root, alive, go }) {
    root.innerHTML = `
      <div class="page-head">
        <div>
          <h1 class="page-title" tabindex="-1" data-page-title>My <em>clients</em></h1>
          <p class="page-sub" data-count aria-live="polite">Loading…</p>
        </div>
        <button type="button" class="btn-solid btn-sm" data-action="add">${icon("plus", "w-4 h-4")} Add client</button>
      </div>
      <p class="mt-3 text-xs text-slate-600">${icon("lock", "w-3.5 h-3.5 inline -mt-0.5")} Phone numbers are stored locked and shown masked.</p>
      <div data-list><div class="c-list">${skeletonCards(4, "h-[72px]")}</div></div>`;

    const list = $("[data-list]", root);
    const load = async () => {
      const res = await api("/api/clients");
      if (!alive()) return;
      if (!res.ok) { list.innerHTML = errorState(res.error); return; }
      const all = res.data;
      $("[data-count]", root).textContent = `${all.length} client${all.length === 1 ? "" : "s"} · tap one to see the flats that fit`;
      list.innerHTML = all.length
        ? `<ul class="c-list stagger">${all.map(clientRow).join("")}</ul>`
        : emptyState({ eyebrow: "No clients yet", say: "Say what a client needs. Cheeti finds the flats.", action: "add", label: "Add your first client", art: "clients" });
    };
    const add = () => openAddClient({ onSaved: (c) => go(`#/clients/${encodeURIComponent(c.id)}`) });

    // A merge (in the detail pane beside this list) drops the merged card at once.
    const onMerged = (event) => {
      if (!alive()) { document.removeEventListener("cheeti:merged", onMerged); return; }
      if (event.detail.kind !== "client") return;
      list.querySelectorAll(`[href="#/clients/${CSS.escape(encodeURIComponent(event.detail.deleted))}"]`).forEach((a) => (a.closest("li") || a).remove());
      load();
    };
    document.addEventListener("cheeti:merged", onMerged);

    root.addEventListener("click", (event) => {
      const el = event.target.closest("[data-action]");
      if (!el) return;
      if (el.dataset.action === "add") add();
      if (el.dataset.action === "retry") { list.innerHTML = `<div class="c-list">${skeletonCards(4, "h-[72px]")}</div>`; load(); }
    });
    await load();
  },
};

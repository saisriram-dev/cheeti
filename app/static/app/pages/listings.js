// #/listings: search + filter chips (Rent/Sale, BHK, Active/Closed, area) over the broker's listings.

import { api } from "../api.js";
import { listingCard } from "../components/cards.js";
import { $, $$, emptyState, errorState, esc, icon, skeletonCards } from "../ui.js";

// Filters survive moving between pages (not reloads).
const filters = { q: "", deal: "", bhk: "", status: "active", area: "" };

function chip(group, value, label) {
  return `<button type="button" class="fchip" data-f="${group}" data-v="${esc(value)}" aria-pressed="${filters[group] === value}">${esc(label)}</button>`;
}

function fits(L) {
  if (filters.deal && L.deal !== filters.deal) return false;
  if (filters.status && (L.status || "active") !== filters.status) return false;
  if (filters.bhk) {
    const n = Number(L.bhk) || 0;
    if (filters.bhk === "4" ? n < 4 : n !== Number(filters.bhk)) return false;
  }
  if (filters.area && L.locality !== filters.area) return false;
  const q = filters.q.trim().toLowerCase();
  if (q) {
    const hay = [L.id, L.locality, L.bhk ? `${L.bhk}bhk` : "", L.deal, L.notes, L.furnishing, L.rent, L.price].join(" ").toLowerCase();
    if (!q.split(/\s+/).every((w) => hay.includes(w))) return false;
  }
  return true;
}

export default {
  title: "Listings",
  async render({ root, alive }) {
    let all = [];
    let drawn = false;   // the list fades up once, not on every keystroke
    root.innerHTML = `
      <div class="page-head">
        <div>
          <h1 class="page-title" tabindex="-1" data-page-title>My <em>listings</em></h1>
          <p class="page-sub" data-count aria-live="polite">Loading…</p>
        </div>
        <div class="row-btns">
          <a href="#/long" class="btn-outline btn-sm" data-long-link>${icon("mic", "w-4 h-4")} Long recording (up to 5 min)</a>
          <a href="#/home" class="btn-solid btn-sm">${icon("mic", "w-4 h-4")} New listing</a>
        </div>
      </div>
      <div class="search mt-4">
        ${icon("search")}
        <label for="l-search" class="sr-only">Search listings</label>
        <input id="l-search" type="search" class="field" placeholder="Search: Kondapur, 2bhk, L03…" value="${esc(filters.q)}" autocomplete="off">
      </div>
      <div class="filters mt-3" role="group" aria-label="Filters">
        ${chip("deal", "", "All")}${chip("deal", "rent", "Rent")}${chip("deal", "sale", "Sale")}
        ${chip("status", "active", "Active")}${chip("status", "closed", "Closed")}${chip("status", "", "Any status")}
      </div>
      <div class="filters" role="group" aria-label="More filters">
        ${chip("bhk", "", "Any BHK")}${chip("bhk", "1", "1BHK")}${chip("bhk", "2", "2BHK")}${chip("bhk", "3", "3BHK")}${chip("bhk", "4", "4+BHK")}
        <label for="l-area" class="sr-only">Area</label>
        <select id="l-area" class="fselect" data-area><option value="">All areas</option></select>
      </div>
      <div data-list><div class="l-grid">${skeletonCards(4, "h-28")}</div></div>`;

    const list = $("[data-list]", root);
    const draw = () => {
      const shown = all.filter(fits);
      $("[data-count]", root).textContent = `${shown.length} of ${all.length} listing${all.length === 1 ? "" : "s"}`;
      if (!all.length) {
        list.innerHTML = emptyState({ eyebrow: "No listings yet", say: "Speak your first flat. It takes ten seconds.", href: "#/home", label: "Speak a listing", art: "listings" });
      } else if (!shown.length) {
        list.innerHTML = emptyState({ eyebrow: "Nothing matches", say: "No listing fits these filters.", action: "clear", label: "Clear filters", art: "listings" });
      } else {
        list.innerHTML = `<ul class="l-grid${drawn ? "" : " stagger"}">${shown.map(listingCard).join("")}</ul>`;
        drawn = true;
      }
    };
    const syncChips = () => $$("[data-f]", root).forEach((b) => b.setAttribute("aria-pressed", String(filters[b.dataset.f] === b.dataset.v)));
    const load = async (quiet = false) => {
      if (!quiet) list.innerHTML = `<div class="l-grid">${skeletonCards(4, "h-28")}</div>`;
      const res = await api("/api/listings");
      if (!alive()) return;
      if (!res.ok) { list.innerHTML = errorState(res.error); $("[data-count]", root).textContent = ""; return; }
      all = res.data;
      const areas = [...new Set(all.map((L) => L.locality).filter(Boolean))].sort();
      if (filters.area && !areas.includes(filters.area)) filters.area = "";
      $("[data-area]", root).innerHTML = `<option value="">All areas</option>${areas.map((a) => `<option value="${esc(a)}" ${a === filters.area ? "selected" : ""}>${esc(a)}</option>`).join("")}`;
      draw();
    };

    root.addEventListener("click", (event) => {
      const f = event.target.closest("[data-f]");
      if (f) { filters[f.dataset.f] = f.dataset.v; syncChips(); draw(); return; }
      const el = event.target.closest("[data-action]");
      if (!el) return;
      if (el.dataset.action === "retry") load();
      if (el.dataset.action === "clear") {
        Object.assign(filters, { q: "", deal: "", bhk: "", status: "", area: "" });
        $("#l-search", root).value = "";
        $("[data-area]", root).value = "";
        syncChips();
        draw();
      }
    });
    // A merge (here or in the detail pane beside this list) drops the merged card at once.
    const onMerged = (event) => {
      if (!alive()) { document.removeEventListener("cheeti:merged", onMerged); return; }
      if (event.detail.kind !== "listing") return;
      all = all.filter((L) => L.id !== event.detail.deleted);
      draw();
      load(true);
    };
    document.addEventListener("cheeti:merged", onMerged);
    $("#l-search", root).addEventListener("input", (event) => { filters.q = event.target.value; draw(); });
    $("[data-area]", root).addEventListener("change", (event) => { filters.area = event.target.value; draw(); });
    await load();
  },
};

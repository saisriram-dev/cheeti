// Small cards shared by pages: a saved listing slip, a client row.

import { esc, freshnessChips, icon, listingSummary, money } from "../ui.js";
import { avatar } from "./kit.js";

/** A saved listing as a paper slip; the whole card opens #/listings/<id>. */
export function listingCard(L) {
  const s = listingSummary(L);
  const closed = L.status === "closed";
  return `
    <li>
      <a href="#/listings/${esc(L.id)}" class="l-card" aria-label="${esc(`${s.what}, ${s.price}, ${L.id}`)}">
        <div class="inv-slip${closed ? " closed" : ""}">
          ${closed ? `<span class="rubber" aria-hidden="true">${L.deal === "sale" ? "SOLD" : "RENTED"}</span>` : ""}
          <div class="flex items-center gap-3">
            <span class="l-thumb${L.deal === "sale" ? " sale" : ""}${closed ? " closed" : ""}" aria-hidden="true">${L.bhk ? `${esc(L.bhk)}B` : icon("home", "w-5 h-5")}</span>
            <p class="inv-title min-w-0 flex-1 truncate-1" title="${esc(s.what)}">${esc(s.what)}</p>
            <span class="id-tag flex-none">${esc(L.id)}</span>
          </div>
          <p class="inv-price mt-2"><b class="font-num">${esc(s.price)}</b> <span class="font-normal text-slate-500">· ${esc(s.deal)}</span></p>
          <div class="l-meta">${freshnessChips(L)}</div>
        </div>
      </a>
    </li>`;
}

/** "Rent · 2/3BHK · Kondapur, Gachibowli · ₹30,000 · car parking" */
export function clientNeed(c) {
  return [
    c.deal === "sale" ? "Buy" : "Rent",
    c.bhk && c.bhk.length ? `${c.bhk.join("/")}BHK` : null,
    (c.localities || []).join(", ") || "any area",
    c.budget ? `₹${money(c.budget)}` : null,
    c.parking === "car" ? "car parking" : null,
  ].filter(Boolean).join(" · ");
}

export function clientRow(c) {
  return `
    <li>
      <a href="#/clients/${esc(c.id)}" class="c-row" aria-label="${esc(`${c.name}: ${clientNeed(c)}`)}">
        ${avatar(c.name)}
        <span class="min-w-0">
          <span class="block font-semibold truncate" title="${esc(c.name)}">${esc(c.name)}</span>
          <span class="block text-sm text-slate-600 truncate" title="${esc(clientNeed(c))}">${esc(clientNeed(c))}</span>
          ${c.phone_masked ? `<span class="block text-xs text-slate-500 font-num">${icon("lock", "w-3 h-3 inline -mt-0.5")} ${esc(c.phone_masked)}</span>` : ""}
        </span>
        <span class="chev">${icon("chev", "w-5 h-5")}</span>
      </a>
    </li>`;
}

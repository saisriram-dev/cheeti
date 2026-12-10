// "Share blind to Cheeti Network" on a listing: the switch, and the sheet that shows
// exactly what other brokers will see (never the owner, address, exact amount or your name).

import { choiceLabel, esc, icon, sheet, shortDate } from "../ui.js";

/** The switch box for a listing; `net` is GET /api/network/share/<id> (null while loading). */
export function netShareHTML(net) {
  if (!net) return `<section class="card card-pad net-share" aria-label="Cheeti Network"><span class="sk h-11 w-full"></span></section>`;
  if (net.error) {
    return `<section class="card card-pad net-share" aria-label="Cheeti Network">
      <p class="text-sm">Couldn't load network sharing.</p>
      <button type="button" class="btn-outline btn-sm mt-2" data-action="net-retry">${icon("retry", "w-4 h-4")} Retry</button></section>`;
  }
  const on = Boolean(net.shared);
  const sub = !net.can_share && !on ? "Only active listings can be shared."
    : on ? "Shared blind. Brokers see only BHK, area and a ₹ band." : "Off. Only you can see this listing.";
  return `
    <section class="card card-pad net-share" aria-label="Cheeti Network">
      <div class="flex items-center gap-3">
        <span class="m-ico" aria-hidden="true">${icon("network", "w-5 h-5")}</span>
        <div class="min-w-0 flex-1">
          <p id="net-switch-label" class="font-semibold">Share blind to Cheeti Network</p>
          <p class="text-xs text-slate-600">${esc(sub)}</p>
        </div>
        <button type="button" class="switch" role="switch" aria-checked="${on}" aria-labelledby="net-switch-label"
          data-action="net-toggle" ${!net.can_share && !on ? "disabled" : ""}><span class="switch-knob" aria-hidden="true"></span></button>
      </div>
      <button type="button" class="btn-outline btn-sm mt-2" data-action="net-preview">${icon("lock", "w-4 h-4")} What other brokers see</button>
    </section>`;
}

/** The blind card exactly as other brokers get it. */
function blindCardHTML(net) {
  const c = net.card || {};
  const chips = [c.deal === "sale" ? "For sale" : "For rent", choiceLabel("furnishing", c.furnishing),
    choiceLabel("parking", c.parking), choiceLabel("tenant", c.tenant), c.available_from ? `From ${shortDate(c.available_from)}` : ""]
    .filter(Boolean).map((t) => `<span class="tag tag-paper">${esc(t)}</span>`).join("");
  return `
    <div class="net-card">
      <p class="eyebrow">What other brokers see</p>
      <p class="net-line mt-1">${esc(net.preview)}</p>
      <div class="mt-2 flex flex-wrap gap-1.5">${chips}</div>
      <p class="net-hidden mt-3">${icon("lock", "w-3.5 h-3.5 flex-none")}<span>Never shown: your owner, address, floor, notes, exact amount, your name or number.</span></p>
    </div>`;
}

/** The preview sheet. `onShare` (optional) adds the "Share blind" button. */
export function previewSheet(net, { onShare = null } = {}) {
  if (!net || net.error) return;
  const s = sheet({
    title: onShare ? "Share this listing blind?" : "What other brokers see",
    body: `${blindCardHTML(net)}
      <p class="text-sm text-slate-600 mt-3">A broker with a matching client can ask for an intro. You decide: accept with a split, or decline. Nothing else is shared until you accept.</p>
      ${onShare ? `<div class="mt-4 grid grid-cols-2 gap-2">
        <button type="button" class="btn-outline" data-sheet-close>Not now</button>
        <button type="button" class="btn-ink" data-share-yes autofocus>Share blind</button></div>`
        : `<button type="button" class="btn-ink w-full mt-4" data-sheet-close autofocus>Done</button>`}`,
  });
  if (onShare) {
    s.el.querySelector("[data-share-yes]").addEventListener("click", () => { s.close(); onShare(); });
  }
}

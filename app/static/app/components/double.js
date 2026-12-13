// F14: "Looks like L03 — Merge / Keep both". Shown when a save says possible_duplicate.
// Nothing is merged unless the broker taps Merge.

import { api, app } from "../api.js";
import { $, closeSheet, esc, sheet, toast } from "../ui.js";

/** After a merge: drop the merged card from what the app keeps in memory (the group inbox
 *  result, a fresh result) and tell open pages (lists, inbox) so no reload is needed. */
export function forgetMerged(kind, deleted, into) {
  app.results.delete(deleted);
  const inbox = app.inbox;
  if (kind === "listing" && inbox && Array.isArray(inbox.listings)) {
    const gone = inbox.listings.find((x) => x.id === deleted);
    if (gone) {
      const kept = inbox.listings.find((x) => x.id === into);
      if (kept) kept.seen_count = (Number(kept.seen_count) || 1) + (Number(gone.seen_count) || 1);
      inbox.listings = inbox.listings.filter((x) => x.id !== deleted);
      if (inbox.summary) {
        inbox.summary.listings_found = Math.max(0, (Number(inbox.summary.listings_found) || 1) - 1);
        inbox.summary.duplicates_merged = (Number(inbox.summary.duplicates_merged) || 0) + 1;
      }
    }
  }
  document.dispatchEvent(new CustomEvent("cheeti:merged", { detail: { kind, deleted, into } }));
}

/** Open the sheet. kind: "listing" | "client"; double: {listing_id|client_id, title}.
 *  Resolves "merged" (into the old id) or "kept". */
export function doublePrompt({ kind, newId, double }) {
  const into = kind === "listing" ? double.listing_id : double.client_id;
  const what = kind === "listing" ? "listing" : "client";
  return new Promise((resolve) => {
    let done = false;
    const finish = (out) => { if (!done) { done = true; resolve(out); } };
    const s = sheet({
      title: `Looks like ${into}`,
      label: `Possible duplicate ${what}`,
      onClose: () => finish("kept"),
      body: `
        <p class="guide-say">This new ${what} (${esc(newId)}) looks the same as one you already have:</p>
        <p class="card card-pad mt-3 font-semibold"><span class="font-num">${esc(into)}</span> · ${esc(double.title || "")}</p>
        <p class="text-sm text-slate-600 mt-2">Merge keeps ${esc(into)}, fills its empty details from the new one and moves its deals. Nothing changes if you keep both.</p>
        <p class="form-err" data-err role="alert" hidden></p>
        <div class="grid grid-cols-2 gap-2 mt-4">
          <button type="button" class="btn-outline" data-keep>Keep both</button>
          <button type="button" class="btn-solid" data-merge>Merge</button>
        </div>`,
    });
    $("[data-keep]", s.el).addEventListener("click", () => { finish("kept"); closeSheet(); });
    $("[data-merge]", s.el).addEventListener("click", async () => {
      const path = kind === "listing" ? `/api/listings/${encodeURIComponent(newId)}/merge`
        : `/api/clients/${encodeURIComponent(newId)}/merge`;
      const res = await api(path, { method: "POST", body: { into } });
      if (!res.ok) {
        const err = $("[data-err]", s.el);
        err.textContent = res.error;
        err.hidden = false;
        return;
      }
      forgetMerged(kind, newId, into);
      toast(`Merged into ${into}`);
      finish("merged");
      closeSheet();
    });
  });
}

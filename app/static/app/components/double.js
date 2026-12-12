// F14: "Looks like L03 — Merge / Keep both". Shown when a save says possible_duplicate.
// Nothing is merged unless the broker taps Merge.

import { api } from "../api.js";
import { $, closeSheet, esc, sheet, toast } from "../ui.js";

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
      toast(`Merged into ${into}`);
      finish("merged");
      closeSheet();
    });
  });
}

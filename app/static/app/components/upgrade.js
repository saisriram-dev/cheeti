// A 402 "plan limit" anywhere -> this sheet: what Cheeti says (in the broker's language) + See plans.

import { app, sayLang } from "../api.js";
import { closeSheet, esc, sheet } from "../ui.js";

const KIND = {
  voice_note: "Voice notes this month",
  active_listing: "Active listings",
  network_request: "Network intro requests this month",
  team: "Teams",
};

/** Open the upgrade sheet for a 402 body {kind, used, limit, upgrade_to, say}. */
export function upgradeSheet(limit) {
  const say = (limit && limit.say) || {};
  const lang = sayLang(app.me);
  const line = say[lang] || say.en || "You've reached your plan's limit.";
  const english = lang !== "en" && say.en ? `<p class="text-sm text-slate-600 mt-2">${esc(say.en)}</p>` : "";
  const target = limit && limit.upgrade_to === "team" ? "Team" : "Pro";
  const meter = limit && limit.limit ? `<p class="plan-meter-label mt-4"><span>${esc(KIND[limit.kind] || "Usage")}</span><b class="font-num">${esc(limit.used)}/${esc(limit.limit)}</b></p>
      <span class="plan-meter is-full" aria-hidden="true"><span style="width:100%"></span></span>` : "";
  const s = sheet({
    title: `Upgrade to ${target}`,
    body: `
      <p class="text-[17px] font-semibold" lang="${esc(lang)}">${esc(line)}</p>
      ${english}
      ${meter}
      <p class="text-sm text-slate-600 mt-3">Nothing you saved is deleted. Only new ones wait for a bigger plan.</p>
      <div class="mt-5 grid grid-cols-2 gap-2">
        <button type="button" class="btn-outline" data-sheet-close>Not now</button>
        <a href="#/plans" class="btn-solid" data-see-plans autofocus>See plans</a>
      </div>`,
  });
  s.el.querySelector("[data-see-plans]").addEventListener("click", () => closeSheet());
}

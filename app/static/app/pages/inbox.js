// #/inbox: Group inbox: import a WhatsApp broker-group export (or the sample) -> clean cards.

import { api, app } from "../api.js";
import { headline } from "../components/result.js";
import { $, colourFor, display, emptyState, errorState, esc, icon, initials, ms, plural, skeletonCards, toast } from "../ui.js";

const TIMEOUT_MS = 90000;            // a .zip with voice notes can take a while
const MAX_BYTES = 20 * 1024 * 1024;
const CHAT_NAME = /\.(txt|zip)$/i;

function summary(s, t) {
  const chip = (text, cls = "tag-paper") => `<span class="tag ${cls}">${esc(text)}</span>`;
  return [
    chip(plural(s.messages, "message")),
    chip(plural(s.listings_found, "listing"), "tag-saffron"),
    s.duplicates_merged ? chip(`${plural(s.duplicates_merged, "repost")} merged`) : "",
    chip(plural(s.requirements, "client requirement")),
    s.voice_notes_skipped ? chip(`${plural(s.voice_notes_skipped, "voice note")} skipped`, "tag-closed") : "",
    t && t.total !== undefined ? chip(`Total ${ms(t.total)}`, "") : "",
  ].join("");
}

function topMatch(item) {
  const top = (item.matches || [])[0];
  if (!top) return '<p class="mt-3 text-xs text-slate-600">No saved client fits yet (score 50+).</p>';
  const first = display("name", top.name);
  return `
    <div class="mt-3 flex items-center gap-2 rounded-xl border border-slate-200 bg-white/70 p-2">
      <span class="avatar w-10 h-10 rounded-full flex items-center justify-center text-[11px] font-bold flex-none" style="background:${colourFor(top.name)}" aria-hidden="true">${esc(initials(top.name))}</span>
      <div class="min-w-0 flex-1">
        <p class="text-sm font-semibold truncate">${esc(first)}${/\(sample\)/i.test(top.name) ? '<span class="text-xs font-normal text-slate-500"> (sample)</span>' : ""}</p>
        <p class="text-xs text-slate-600">Top match · score ${esc(top.score)}</p>
      </div>
      <a href="${esc(top.whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline !px-3 !min-h-[44px] flex-none text-sm" data-toast="Opening WhatsApp"${item.id && top.client_id ? ` data-deal-listing="${esc(item.id)}" data-deal-client="${esc(top.client_id)}"` : ""} aria-label="Send to ${esc(first)} on WhatsApp">${icon("chat", "w-5 h-5")} WhatsApp</a>
    </div>`;
}

function listingHTML(item) {
  const h = headline(item);
  const seen = Number(item.seen_count) || 1;
  const checks = (item.fields || []).filter((f) => f.status === "yellow" || f.status === "red").length;
  return `
    <li class="inv-slip flex flex-col">
      <div class="flex flex-wrap items-center gap-1.5">
        <span class="tag ${seen > 1 ? "tag-saffron" : ""}">Seen ${seen}× · ${esc(plural(item.broker_count || 1, "broker"))}</span>
        ${checks ? `<span class="tag tag-amber">${checks} to check</span>` : ""}
        <span class="id-tag ml-auto">${esc(item.id || "")}</span>
      </div>
      <div class="mt-2 flex items-start justify-between gap-2">
        <div class="min-w-0"><p class="eyebrow">${esc(h.pill)}</p><h3 class="inv-title break-words">${esc(h.title)}</h3></div>
        <p class="inv-price flex-none text-right">${esc(h.big)}${h.small ? `<span class="block text-xs font-normal text-slate-500 mt-0.5">${esc(h.small)}</span>` : ""}</p>
      </div>
      ${topMatch(item)}
      <a href="#/listings/${esc(item.id)}" class="btn-ink !px-3 text-sm mt-3" data-open="${esc(item.id)}" aria-label="Open ${esc(h.title)} as a full listing">Open listing</a>
    </li>`;
}

function requirementHTML(r, i) {
  const h = headline(r);
  const matches = r.matches || [];
  const rows = matches.map((m) => `
    <li class="flex items-center gap-2 py-2">
      <span class="text-xs font-semibold text-slate-600 w-10 flex-none">${esc(m.listing_id)}</span>
      <div class="min-w-0 flex-1"><p class="text-sm font-semibold truncate">${esc(m.title)}</p><p class="text-xs text-slate-600">Score ${esc(m.score)}</p></div>
      <a href="${esc(m.whatsapp_url)}" target="_blank" rel="noopener" class="btn-outline !px-3 !min-h-[44px] flex-none" data-toast="Opening WhatsApp" aria-label="Send ${esc(m.title)} on WhatsApp">${icon("chat", "w-5 h-5")}</a>
    </li>`).join("");
  return `
    <li class="rounded-2xl border border-saffron bg-saffron/15 p-4 min-w-0">
      <p class="eyebrow">${esc(h.pill)}</p>
      <h3 class="inv-title break-words">${esc(h.title)}</h3>
      <p class="font-num text-xl leading-none mt-1">${esc(h.big)} <span class="font-sans text-xs text-slate-600">${esc(h.small)}</span></p>
      ${rows ? `<p class="eyebrow mt-3">${esc(plural(matches.length, "flat"))} fit</p><ul class="divide-y divide-ink/10">${rows}</ul>` : '<p class="mt-3 text-sm">No listing fits yet (score 50+).</p>'}
      <button type="button" class="btn-outline w-full mt-3 text-sm" data-action="open-ask" data-index="${i}">Open in Ask inventory</button>
    </li>`;
}

function inboxHTML(d) {
  const notes = (d.notes || []).map((n) => `<li>${esc(n)}</li>`).join("");
  const listings = (d.listings || []).map(listingHTML).join("");
  const reqs = (d.requirements || []).map(requirementHTML).join("");
  return `
    <div class="guide">
      <div class="flex items-start justify-between gap-2">
        <div class="flex flex-wrap gap-1.5" aria-label="Import summary">${summary(d.summary || {}, d.timings_ms)}</div>
        <button type="button" class="icon-btn -mr-2 -mt-2 flex-none" data-action="close" aria-label="Close the group inbox">${icon("close", "w-5 h-5")}</button>
      </div>
      ${notes ? `<ul class="mt-2 space-y-0.5 text-xs text-slate-600 list-disc pl-4">${notes}</ul>` : ""}
      ${listings ? `<p class="eyebrow mt-6">${esc(plural(d.listings.length, "unique listing"))} · saved to My listings</p><ul class="mt-4 grid gap-4 sm:grid-cols-2">${listings}</ul>` : ""}
      ${reqs ? `<p class="eyebrow mt-6">Client requirements</p><ul class="mt-3 grid gap-3 sm:grid-cols-2">${reqs}</ul>` : ""}
    </div>`;
}

export default {
  title: "Group inbox",
  back: "#/home",
  render({ root, alive, go }) {
    let retry = null;
    let busy = false;
    root.innerHTML = `
      <h1 class="page-title" tabindex="-1" data-page-title>Group <em>inbox</em></h1>
      <p class="page-sub">Forty messages of “2BHK available, DM” become a handful of clean cards. Reposts of the same flat merge into one.</p>
      <section class="card card-pad mt-4" aria-label="Import a chat">
        <ol class="how-list"><li>In WhatsApp, open the broker group → ⋮ → More → Export chat</li><li>Pick the .txt (or .zip with media) here</li></ol>
        <div class="mt-4 flex flex-wrap gap-2">
          <label class="btn-ink cursor-pointer" for="inbox-file">${icon("upload", "w-4 h-4")} Upload chat export</label>
          <input id="inbox-file" type="file" class="sr-only" accept=".txt,.zip,text/plain,application/zip">
          <button type="button" class="btn-outline" data-action="sample">Try a sample group chat</button>
        </div>
      </section>
      <div class="mt-4" data-out aria-live="polite"></div>`;
    const out = $("[data-out]", root);
    const empty = () => emptyState({ eyebrow: "No chat imported yet", say: "One card per flat. Client requirements matched to your listings.", action: "sample", label: "Try a sample group chat" });
    const show = (d) => { app.inbox = d; out.innerHTML = d ? inboxHTML(d) : empty(); };
    const run = async (request, again) => {
      if (busy) { toast("Still reading the last chat…"); return; }
      busy = true;
      retry = again;
      out.innerHTML = `<div aria-busy="true" aria-label="Reading the group chat"><div class="flex flex-wrap gap-1.5"><span class="sk h-6 w-24"></span><span class="sk h-6 w-20"></span></div><div class="mt-4 grid gap-3 sm:grid-cols-2">${skeletonCards(4, "h-40")}</div></div>`;
      const res = await request();
      busy = false;
      if (!alive()) return;
      if (!res.ok) { out.innerHTML = errorState(res.error, { title: "That chat didn't go through" }); return; }
      show(res.data);
      const n = (res.data.listings || []).length;
      if (n) toast(`${plural(n, "listing")} saved`, { href: "#/listings", label: "See listings" });
    };
    const sample = () => run(() => api("/api/samples/group/run", { method: "POST", timeout: TIMEOUT_MS }), sample);
    const upload = (file) => {
      if (!file) return;
      if (!CHAT_NAME.test(file.name || "")) { toast("Pick the WhatsApp export: a .txt or .zip file"); return; }
      if (!file.size || file.size > MAX_BYTES) { toast("That file is empty or too big (max 20 MB)"); return; }
      run(() => {
        const form = new FormData();
        form.append("file", file, file.name);
        return api("/api/import/whatsapp", { method: "POST", form, timeout: TIMEOUT_MS });
      }, () => upload(file));
    };

    root.addEventListener("change", (event) => {
      if (event.target.id === "inbox-file") { upload(event.target.files && event.target.files[0]); event.target.value = ""; }
    });
    root.addEventListener("click", (event) => {
      const open = event.target.closest("[data-open]");
      if (open && app.inbox) {
        const item = (app.inbox.listings || []).find((x) => x.id === open.dataset.open);
        if (item) app.results.set(item.id, { ...item, via: "group message" });
        return;
      }
      const el = event.target.closest("[data-action]");
      if (!el) return;
      const action = el.dataset.action;
      if (action === "sample") sample();
      else if (action === "retry") { if (retry) retry(); else show(null); }
      else if (action === "close") show(null);
      else if (action === "open-ask" && app.inbox) {
        const r = (app.inbox.requirements || [])[Number(el.dataset.index)];
        if (r) { app.ask = r; go("#/ask"); }
      }
    });
    show(app.inbox);
  },
};

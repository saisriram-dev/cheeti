// #/listings/<id>: the full result: field chips with inline fixes, Hear it, Say / Type a fix,
// clients who fit, share buttons, share card, Mark rented/sold and Available again.

import { api, app } from "../api.js";
import { chitHTML, resultSkeleton, tailHTML } from "../components/result.js";
import { revealNumber } from "../components/pin.js";
import { bindDeals, dealsSection, followDeals } from "../components/deals.js";
import { netShareHTML, previewSheet } from "../components/netshare.js";
import { whoSheet } from "../components/safesplit.js";
import { doublePrompt } from "../components/double.js";
import { progress } from "../lib/progress.js";
import { shareCard } from "../share.js";
import { $, closeSheet, copyText, display, errorState, esc, fillBars, icon, sheet, toast } from "../ui.js";
import { capture, say } from "../voice.js";

const LISTING_KEYS = ["deal", "property_type", "bhk", "locality", "area_sqft", "floor", "rent", "price",
  "deposit", "maintenance", "furnishing", "facing", "parking", "tenant", "available_from", "owner_name", "notes"];

/** Owner box: name + masked number + "Show owner number" (PIN, then 30 seconds). */
function ownerHTML(r) {
  const L = r.listing || {};
  if (!L.phone_masked) return "";
  return `
    <section class="card card-pad owner-box" aria-label="Owner">
      <span class="m-ico" aria-hidden="true">${icon("lock", "w-5 h-5")}</span>
      <div class="min-w-0">
        <p class="text-xs text-slate-600">Owner${L.owner_name ? ` · ${esc(L.owner_name)}` : ""} · encrypted, hidden</p>
        <p class="font-num text-lg font-semibold"><span data-number>${esc(L.phone_masked)}</span></p>
      </div>
      <button type="button" class="btn-outline owner-reveal" data-action="reveal-owner">Show owner number</button>
    </section>`;
}

function changedFields(prev, next) {
  const out = {};
  if (!prev || !next) return out;
  for (const key of LISTING_KEYS) {
    if (JSON.stringify(prev[key] ?? null) !== JSON.stringify(next[key] ?? null)) out[key] = display(key, prev[key]);
  }
  return out;
}

export default {
  title: (route) => `Listing ${route.params.id}`,
  back: "#/listings",
  async render({ root, params, alive, go }) {
    const id = String(params.id || "").toUpperCase();
    const view = { editing: null, via: "", changed: null, localities: [] };
    let r = null;
    let busy = false;
    let follow = null;
    let net = null;   // GET /api/network/share/<id>: shared?, can_share, preview
    const DEALS_EMPTY = "No deal yet. Tap Send on WhatsApp on a client above to start one.";
    const drawDeals = (deals) => {
      const slot = $("[data-deals]", root);
      if (slot) slot.innerHTML = dealsSection(deals, DEALS_EMPTY);
    };

    const paint = () => {
      for (const f of r.fields || []) if (f.options && f.options.length) view.localities = f.options;
      root.innerHTML = `
        <datalist id="loc-list">${view.localities.map((n) => `<option value="${esc(n)}"></option>`).join("")}</datalist>
        <div class="result-wrap max-w-3xl mx-auto"><div class="story">${chitHTML(r, view)}${ownerHTML(r)}<div data-net-share>${netShareHTML(net)}</div>${tailHTML(r)}</div>
          <div class="card card-pad mt-4" data-deals>${dealsSection(follow ? follow.get() : null, DEALS_EMPTY)}</div></div>`;
      const focusMe = $("[data-autofocus]", root);
      if (focusMe) { const input = focusMe.parentElement.querySelector("input, select"); if (input) input.focus(); }
      fillBars(root);
      if (!follow) follow = followDeals({ url: `/api/deals?listing_id=${encodeURIComponent(r.id)}`, alive, draw: drawDeals });
      if (view.changed) {
        setTimeout(() => root.querySelectorAll(".old").forEach((el) => el.remove()), 1800);
        view.changed = null;
      }
    };

    const accept = (res, { prev = null, saved = "" } = {}) => {
      if (!res.ok) return false;
      const keepAudio = r && r.audio_url && !res.data.audio_url ? { audio_url: r.audio_url } : {};
      r = { ...res.data, ...keepAudio };
      const changed = prev ? changedFields(prev, r.listing) : null;
      view.editing = null;
      view.changed = changed;
      paint();
      const nothing = changed && !Object.keys(changed).length && saved === "Updated";
      if (saved) toast(nothing ? "Nothing changed — try e.g. “rent 27 thousand”" : saved);
      return true;
    };

    const alert = (message, retry) => {
      const slot = $("#chit-alert", root);
      if (!slot) { toast(message); return; }
      slot.innerHTML = `
        <div class="mt-3 rounded-xl border border-slate-200 bg-paper p-3" role="alert">
          <p class="text-sm font-semibold">That fix didn't go through</p>
          <p class="text-sm text-slate-600 mt-0.5">${esc(message)}</p>
          <button type="button" class="btn-outline mt-2" data-action="${retry}">${icon("retry", "w-4 h-4")} Try again</button>
        </div>`;
    };

    const guarded = async (fn) => {
      if (busy) { toast("Still working on the last one…"); return; }
      busy = true;
      try { await fn(); } finally { busy = false; }
    };

    // F14: "Looks like L03" -> Merge (go to L03) or Keep both (stay here).
    const askDouble = async (double) => {
      const out = await doublePrompt({ kind: "listing", newId: r.id, double });
      if (out === "merged" && alive()) go(`#/listings/${encodeURIComponent(double.listing_id)}`);
    };

    const load = async () => {
      root.innerHTML = `<div class="max-w-3xl mx-auto">${resultSkeleton()}</div>`;
      const cached = app.results.get(id);
      if (cached) {
        app.results.delete(id);
        view.via = cached.via || "";
        r = cached;
        paint();
        if (cached.possible_duplicate) askDouble(cached.possible_duplicate);
        return;
      }
      const res = await api(`/api/listings/${encodeURIComponent(id)}`);
      if (!alive()) return;
      if (!res.ok) {
        root.innerHTML = `<div class="max-w-3xl mx-auto">${res.status === 404
          ? `<div class="guide empty"><p class="eyebrow">Not found</p><p class="guide-say">Listing ${esc(id)} isn't in your inventory.</p><a href="#/listings" class="btn-solid">See my listings</a></div>`
          : errorState(res.error)}</div>`;
        return;
      }
      r = res.data;
      paint();
    };

    // The fix's words show at once under the fix box (#chit-alert), then the listing redraws.
    const working = (words) => {
      const slot = $("#chit-alert", root);
      if (slot) slot.innerHTML = words ? `<p class="progress-line" role="status" aria-live="polite">${esc(words)}</p>` : "";
    };
    const amend = (text, retry = "say-fix") => guarded(async () => {
      const prev = r.listing;
      const stop = progress(working, "update");
      const res = await api(`/api/listings/${encodeURIComponent(r.id)}/amend`, { method: "POST",
        body: { text, source: retry === "say-fix" ? "speech" : undefined } });   // spoken fix = a voice note
      stop();
      working("");
      if (!alive()) return;
      if (!accept(res, { prev, saved: "Updated" })) alert(res.error, retry);
    });

    const fix = (field, value) => guarded(async () => {
      const prev = r.listing;
      const res = await api(`/api/listings/${encodeURIComponent(r.id)}/fix`, { method: "POST", body: { field, value } });
      if (!alive()) return;
      if (!accept(res, { prev, saved: "Saved" })) toast(res.error);
    });

    // "New area? Add 'Shanti Nagar'": name (editable) + one optional nearby area -> POST /api/areas,
    // then this listing's locality is set to it. The parser knows it from the next note on.
    const addArea = (heard) => {
      const near = (view.localities || []).map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
      const s = sheet({
        title: "Add a new area",
        body: `<form data-area-form>
            <label for="area-name" class="text-sm font-semibold">Area name</label>
            <input id="area-name" class="field mt-1" value="${esc(heard)}" maxlength="40" autocomplete="off" required>
            <label for="area-near" class="text-sm font-semibold block mt-3">Near which area? <span class="font-normal text-slate-600">(optional, helps matching)</span></label>
            <select id="area-near" class="field mt-1"><option value="">Not sure</option>${near}</select>
            <p class="text-xs text-slate-600 mt-2">Only you see this area. Cheeti will recognise it in your next voice notes.</p>
            <button type="submit" class="btn-ink w-full mt-3">Add and use it</button>
          </form>`,
      });
      $("[data-area-form]", s.el).addEventListener("submit", (event) => {
        event.preventDefault();
        const name = $("#area-name", s.el).value.trim();
        const nearby = $("#area-near", s.el).value;
        if (!name) { toast("Type the area name first"); return; }
        guarded(async () => {
          const res = await api("/api/areas", { method: "POST", body: { name, near: nearby ? [nearby] : [] } });
          if (!alive()) return;
          if (!res.ok) { toast(res.error); return; }
          closeSheet();
          const prev = r.listing;
          const fixed = await api(`/api/listings/${encodeURIComponent(r.id)}/fix`, { method: "POST", body: { field: "locality", value: res.data.area.name } });
          if (!alive()) return;
          if (!accept(fixed, { prev, saved: `Added ${res.data.area.name}` })) toast(fixed.error);
        });
      });
    };

    const drawNet = () => { const slot = $("[data-net-share]", root); if (slot) slot.innerHTML = netShareHTML(net); };
    const loadNet = async () => {
      const res = await api(`/api/network/share/${encodeURIComponent(id)}`);
      if (!alive()) return;
      net = res.ok ? res.data : { error: res.error };
      drawNet();
    };
    const setShared = (shared) => guarded(async () => {
      const res = await api(`/api/network/share/${encodeURIComponent(id)}`, { method: "PUT", body: { shared } });
      if (!alive()) return;
      if (!res.ok) { toast(res.error); return; }
      net = res.data;
      drawNet();
      toast(shared ? "Shared blind. Brokers with a matching client can ask for an intro." : "Stopped sharing. Other brokers can't see it now.");
    });
    const toggleNet = () => {
      if (!net || net.error) { loadNet(); return; }
      if (net.shared) { setShared(false); return; }
      previewSheet(net, { onShare: () => setShared(true) });
    };

    const setStatus = (cmd) => guarded(async () => {
      let res = await api("/api/command", { method: "POST", body: { text: `${r.id} ${cmd}`, inline_question: true } });
      if (!alive()) return;
      if (res.ok && res.data.action === "ask_closed_to") {   // SafeSplit Deal Lock: who took it?
        const who = await whoSheet(res.data);
        if (!who || !alive()) return;
        res = await api("/api/command", { method: "POST", body: { text: `${r.id} ${cmd}`, ...who } });
        if (!alive()) return;
      }
      if (!res.ok) { toast(res.error); return; }
      const done = { closed: r.listing.deal === "sale" ? "Marked sold" : "Marked rented", reopened: "Available again" }[res.data.action];
      const again = await api(`/api/listings/${encodeURIComponent(r.id)}`);
      if (!alive()) return;
      accept(again);
      loadNet();   // a closed listing leaves the network
      const owed = res.data.safesplit && res.data.safesplit.settlement;
      if (owed && owed.intro_id) toast(`${done} · settlement ${owed.settlement_id}: ${owed.partner_name || "partner"}'s share is due in 7 days`, { href: `#/network/deal/${owed.intro_id}`, label: "Open" });
      else toast(done || (res.data.say && res.data.say.en) || "Updated");
    });

    const sayFix = (btn) => capture({
      onState: (on) => {
        btn.setAttribute("aria-pressed", String(on));
        btn.classList.toggle("listening-small", on);
        $("span", btn).textContent = on ? "Listening… tap to stop" : "Say a fix";
      },
      onReading: (on) => { if (on) working("Reading your voice note…"); },
      onInterim: (text) => { const box = $("#fix-text", root); if (box && !/^(Starting|Recording)/.test(text)) box.value = text; },
      onText: (text) => { const box = $("#fix-text", root); if (box) box.value = text; amend(text, "say-fix"); },
      onError: (message) => alert(message, "say-fix"),
    });

    root.addEventListener("click", (event) => {
      const el = event.target.closest("[data-action]");
      if (!el || !r && el.dataset.action !== "retry") return;
      const action = el.dataset.action;
      if (action === "retry") load();
      else if (action === "edit") { view.editing = el.dataset.field; paint(); }
      else if (action === "cancel-edit") { view.editing = null; paint(); }
      else if (action === "hear") {
        const label = $("span", el);
        say(r.readback && r.readback.te, r.readback && r.readback.en, {
          hi: r.language === "hi-en" && r.readback ? r.readback.hi : null,
          kn: r.language === "kn-en" && r.readback ? r.readback.kn : null,
          onState: (on) => { label.textContent = on ? "Stop" : "Hear it"; },
        });
      } else if (action === "say-fix") sayFix(el);
      else if (action === "fix-text-retry") { const form = $("#fix-text-form", root); if (form) form.requestSubmit(); }
      else if (action === "copy") copyText((r.share && r.share.text) || "");
      else if (action === "share-card") shareCard({ ...r.listing, id: r.id });
      else if (action === "add-area") addArea(el.dataset.name);
      else if (action === "status") setStatus(el.dataset.cmd);
      else if (action === "net-toggle") toggleNet();
      else if (action === "net-preview") previewSheet(net, { onShare: net && !net.shared ? () => setShared(true) : null });
      else if (action === "net-retry") loadNet();
      else if (action === "reveal-owner") {
        revealNumber({ url: `/api/listings/${encodeURIComponent(r.id)}/owner-phone`, el: $("[data-number]", root), button: el });
      }
    });
    bindDeals(root, { find: (dealId) => (follow && follow.get() || []).find((d) => d.id === dealId), changed: (deal) => follow.set(deal) });
    root.addEventListener("submit", (event) => {
      const form = event.target;
      event.preventDefault();
      if (form.id === "fix-text-form") {
        const text = $("#fix-text", root).value.trim();
        if (text) amend(text, "fix-text-retry"); else toast("Type a fix first, e.g. rent 27 thousand");
      } else if (form.classList.contains("fix-form")) {
        const value = form.elements.value.value.trim();
        if (!value) { toast("Type or pick a value first"); return; }
        fix(form.dataset.field, value);
      }
    });
    root.addEventListener("change", (event) => {
      const el = event.target;
      if (el.matches("select[data-fix]") && el.value) fix(el.dataset.fix, el.value);
    });
    root.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && view.editing) { view.editing = null; paint(); }
    });
    await load();
    if (alive() && r) loadNet();
    return () => { if (follow) follow.stop(); };
  },
};

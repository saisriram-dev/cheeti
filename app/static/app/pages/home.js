// #/home: greeting, the big mic (speak a listing), Talk mode, Today's brief, quick actions, Deals.

import { api, app, loadSamples, shortName } from "../api.js";
import { bigMicHTML, bindBigMic } from "../components/mic.js";
import { $, esc, icon, sheet, closeSheet, toast } from "../ui.js";
import { VOICE_ERRORS, say, sendNote } from "../voice.js";

function greeting(me) {
  const lang = (me && me.language) || "te-en";
  if (lang === "te-en") return "Namaskaram";
  if (lang === "hi-en") return "Namaste";
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : (h < 17 ? "Good afternoon" : "Good evening");
}

function briefChips(s) {
  return [
    `<span class="tag tag-saffron">${esc(s.active)} active</span>`,
    `<span class="tag tag-paper">${esc(s.new_today)} new today</span>`,
    s.stale ? `<span class="tag tag-amber">${esc(s.stale)} stale — still free?</span>` : "",
    s.closed ? `<span class="tag tag-closed">${esc(s.closed)} closed</span>` : "",
  ].join("");
}

function sampleChip(s) {
  const tag = s.language === "en" ? "EN" : "TE-EN";
  return `<button type="button" class="sample-chip" data-sample="${esc(s.id)}" title="${esc(s.title)}"><span class="tag">${tag}</span><span>${esc(s.title)}</span>${s.audio_url ? icon("speaker", "w-3.5 h-3.5 flex-none opacity-70") : ""}</button>`;
}

export default {
  title: "Home",
  async render({ root, go, alive }) {
    const me = app.me;
    let busy = false;
    root.innerHTML = `
      <div class="stack">
        <div>
          <h1 class="hello" tabindex="-1" data-page-title>${esc(greeting(me))}, <em>${esc(shortName(me))}</em></h1>
          <p class="page-sub">${esc((me && me.city) || "Hyderabad")} · ${me && me.counts ? `${esc(me.counts.listings)} listings · ${esc(me.counts.clients)} clients` : "your inventory, by voice"}</p>
        </div>
        <div class="grid-2">
          <section class="card mic-card" aria-label="Speak a listing">
            ${bigMicHTML()}
            <div class="row-btns mt-4">
              <button type="button" class="btn-outline btn-sm" data-action="type">${icon("note", "w-4 h-4")} Type it instead</button>
              <button type="button" class="btn-ink btn-sm" data-action="talk">${icon("talk", "w-4 h-4")} Talk mode</button>
            </div>
            <div class="samples justify-center" data-samples aria-label="Try a sample"><span class="sk h-11 w-40"></span><span class="sk h-11 w-40"></span></div>
          </section>
          <div class="stack">
            <section class="card card-pad brief-card" aria-labelledby="brief-title">
              <div class="flex items-center gap-4">
                <button type="button" class="play-btn" data-action="brief" aria-pressed="false" aria-label="Play today's brief">${icon("play", "w-6 h-6")}</button>
                <div class="min-w-0">
                  <h2 id="brief-title" class="card-title">Today's <em>brief</em></h2>
                  <p class="page-sub muted">What's new, what's stale, who to call.</p>
                </div>
              </div>
              <div class="mt-4 flex flex-wrap gap-1.5" data-brief-stats aria-live="polite"><span class="sk h-6 w-24"></span><span class="sk h-6 w-24"></span></div>
              <p class="brief-text mt-3 text-sm" data-brief-text hidden></p>
            </section>
            <nav class="quick" aria-label="Quick actions">
              <a href="#/ask"><span class="q-ico">${icon("ask", "w-5 h-5")}</span>Ask inventory<span class="q-sub">Find a flat for a client</span></a>
              <a href="#/inbox"><span class="q-ico">${icon("inbox", "w-5 h-5")}</span>Group inbox<span class="q-sub">Clean a WhatsApp group</span></a>
              <a href="#/update"><span class="q-ico">${icon("bolt", "w-5 h-5")}</span>Update by voice<span class="q-sub">“Kondapur 2BHK rented”</span></a>
            </nav>
            <a href="#/deals" class="card card-pad money-card block" aria-label="Deals: track commission, coming soon">
              <p class="eyebrow">Deals · this month</p>
              <p class="money-big mt-2">₹0</p>
              <p class="page-sub">No deals yet. Track every deal and your commission here, soon.</p>
            </a>
          </div>
        </div>
      </div>`;

    const mic = bindBigMic(root, {
      onText: (text) => makeListing(() => api("/api/text", { method: "POST", body: { text, kind: "listing" } }), "voice note"),
      onBlob: (blob, name) => makeListing(() => sendNote(blob, name, "listing"), "voice note"),
      onError: (message) => toast(message),
    });

    /** Run a listing request, then open the new listing. */
    async function makeListing(request, via) {
      if (busy) { toast("Still working on the last one…"); return; }
      busy = true;
      mic.setWorking("Making your listing…");
      const res = await request();
      busy = false;
      if (!alive()) return;
      mic.setWorking("");
      if (!res.ok) { toast(res.error || VOICE_ERRORS.empty); return; }
      const r = res.data;
      if (r.kind === "requirement") { app.ask = r; go("#/ask"); return; }
      app.results.set(r.id, { ...r, via });
      toast("Listing saved");
      go(`#/listings/${encodeURIComponent(r.id)}`);
    }

    function typeSheet() {
      const s = sheet({
        title: "Type a listing",
        body: `<form data-type-form>
            <label for="type-text" class="sr-only">What the owner said</label>
            <textarea id="type-text" rows="4" class="field" autofocus placeholder="Kondapur lo 2BHK, rent 28 thousand, deposit 2 months, car parking, family only"></textarea>
            <button type="submit" class="btn-ink w-full mt-3">Make the listing</button>
          </form>`,
      });
      $("[data-type-form]", s.el).addEventListener("submit", (event) => {
        event.preventDefault();
        const text = $("#type-text", s.el).value.trim();
        if (!text) { toast("Type what the owner said first"); return; }
        closeSheet();
        makeListing(() => api("/api/text", { method: "POST", body: { text, kind: "listing" } }), "typed note");
      });
    }

    function talkSheet() {
      sheet({
        title: "Talk mode is coming soon",
        body: `<p class="text-[15px] text-slate-700">Hands-free: talk to Cheeti like a colleague while you drive between sites. It will list flats, find clients and read you the brief, all by voice.</p>
          <p class="mt-3 text-sm text-slate-600">For now, tap the big mic to speak one listing at a time.</p>
          <button type="button" class="btn-ink w-full mt-5" data-sheet-close autofocus>Got it</button>`,
      });
    }

    async function runSample(id) {
      const sample = (app.samples || []).find((x) => x.id === id);
      if (sample && sample.kind === "requirement") {
        const res = await api(`/api/samples/${encodeURIComponent(id)}/run`, { method: "POST" });
        if (!alive()) return;
        if (!res.ok) { toast(res.error); return; }
        app.ask = res.data;
        go("#/ask");
        return;
      }
      makeListing(() => api(`/api/samples/${encodeURIComponent(id)}/run`, { method: "POST" }), "voice note");
    }

    let brief = null;
    async function loadBrief() {
      const res = await api("/api/brief");
      if (!alive()) return;
      const box = $("[data-brief-stats]", root);
      if (!res.ok) {
        box.innerHTML = '<button type="button" class="btn-ghost btn-sm" data-action="brief-retry">Couldn\'t load the brief · Retry</button>';
        return;
      }
      brief = res.data;
      box.innerHTML = briefChips(brief.stats || {});
    }

    function playBrief(btn) {
      if (!brief) { toast("The brief is still loading"); return; }
      const text = $("[data-brief-text]", root);
      text.textContent = brief.text_en || brief.text_te || "";
      text.hidden = false;
      say(brief.text_te, brief.text_en, {
        onState: (on) => {
          btn.setAttribute("aria-pressed", String(on));
          btn.setAttribute("aria-label", on ? "Stop the brief" : "Play today's brief");
          btn.innerHTML = icon(on ? "stop" : "play", "w-6 h-6");
        },
      });
    }

    root.addEventListener("click", (event) => {
      const sample = event.target.closest("[data-sample]");
      if (sample) { runSample(sample.dataset.sample); return; }
      const el = event.target.closest("[data-action]");
      if (!el) return;
      const action = el.dataset.action;
      if (action === "big-mic") { if (busy) toast("Still working on the last one…"); else mic.toggle(); }
      else if (action === "type") typeSheet();
      else if (action === "talk") talkSheet();
      else if (action === "brief") playBrief(el);
      else if (action === "brief-retry") loadBrief();
    });

    loadBrief();
    const samples = await loadSamples();
    if (!alive()) return;
    $("[data-samples]", root).innerHTML = samples.length
      ? `<p class="w-full text-xs text-slate-600 mt-2">No mic handy? Try a sample:</p>${samples.map(sampleChip).join("")}`
      : "";
  },
};

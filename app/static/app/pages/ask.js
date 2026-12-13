// #/ask: Ask your inventory: a client requirement -> the flats that fit, + "Save as client".

import { api, app, loadSamples } from "../api.js";
import { openAddClient } from "../components/addClient.js";
import { bindMiniMic, miniMicHTML } from "../components/mic.js";
import { askHTML } from "../components/result.js";
import { progress, progressLine } from "../lib/progress.js";
import { $, copyText, emptyState, errorState, esc, fillBars, icon, toast } from "../ui.js";
import { say } from "../voice.js";

function skeleton() {
  const row = '<div class="rounded-2xl border border-slate-200 bg-paper p-3"><span class="sk h-11 w-2/3"></span><span class="sk h-11 w-full mt-3"></span></div>';
  return `<div class="guide space-y-3" aria-busy="true" aria-label="Searching your listings"><span class="sk h-7 w-3/4"></span><span class="sk h-4 w-1/2"></span>${row}${row}</div>`;
}

export default {
  title: "Ask your inventory",
  back: "#/home",
  async render({ root, alive, go }) {
    let r = app.ask;
    app.ask = null;
    let retry = null;
    let busy = false;
    root.innerHTML = `
      <h1 class="page-title" tabindex="-1" data-page-title>Ask your <em>inventory</em></h1>
      <p class="page-sub">Say what a client needs. Cheeti scores every flat you have and shows the best, with reasons.</p>
      <div class="grid-2 mt-4">
        <section class="card card-pad" aria-label="The client's requirement">
          <form data-ask>
            <label for="ask-input" class="text-sm text-slate-700">The client's requirement</label>
            <div class="input-row mt-2">
              <textarea id="ask-input" rows="4" class="field flex-1 min-w-0" placeholder="Client Priya, 2BHK in Kondapur or Gachibowli, budget 30k, car parking">${esc(r ? r.transcript_en || "" : "")}</textarea>
              ${miniMicHTML("Speak the client's requirement")}
            </div>
            <button type="submit" class="btn-ink w-full mt-3">${icon("search", "w-4 h-4")} Find flats</button>
          </form>
          <div class="samples" data-samples></div>
        </section>
        <div data-out aria-live="polite"></div>
      </div>`;
    const out = $("[data-out]", root);
    const input = $("#ask-input", root);
    const empty = () => emptyState({ eyebrow: "No client yet", say: "Say what the client needs, like <q>2BHK in Kondapur, budget 30 thousand</q>", action: "sample", label: "Play a sample client" });
    const show = (result) => {
      r = result;
      out.innerHTML = r ? askHTML(r) : empty();
      fillBars(out);
    };
    const run = async (request, again) => {
      if (busy) { toast("Still working on the last one…"); return; }
      busy = true;
      retry = again;
      out.innerHTML = progressLine("") + skeleton();
      const line = $("[data-progress]", out);
      const stop = progress((text) => { line.textContent = text; }, "client");
      const res = await request();
      stop();
      busy = false;
      if (!alive()) return;
      if (!res.ok) { out.innerHTML = errorState(res.error, { title: "That search didn't go through" }); return; }
      if (res.data.transcript_en && !input.value.trim()) input.value = res.data.transcript_en;
      show(res.data);
      if (window.matchMedia("(max-width: 1023px)").matches) out.scrollIntoView({ block: "start", behavior: "smooth" });
    };
    const ask = (text, source) => run(() => api("/api/text", { method: "POST", body: { text, kind: "requirement", source } }), () => ask(text, source));
    const sample = async () => {
      const samples = await loadSamples();
      const s = samples.find((x) => x.kind === "requirement");
      const sid = s ? s.id : "s5";
      run(async () => {
        const res = await api(`/api/samples/${encodeURIComponent(sid)}/run`, { method: "POST" });
        if (res.ok) input.value = res.data.transcript_en || "";
        return res;
      }, sample);
    };

    const mic = $('[data-action="mini-mic"]', root);
    mic.addEventListener("click", bindMiniMic(mic, input, {
      onText: (text) => ask(text, "speech"),
      onError: (message) => { retry = null; out.innerHTML = errorState(message, { title: "Didn't catch that" }); },
    }));
    root.addEventListener("submit", (event) => {
      event.preventDefault();
      const text = input.value.trim();
      if (!text) { toast("Type what the client needs first"); input.focus(); return; }
      ask(text);
    });
    root.addEventListener("click", (event) => {
      const el = event.target.closest("[data-action]");
      if (!el) return;
      const action = el.dataset.action;
      if (action === "sample") sample();
      else if (action === "retry") { if (retry) retry(); else show(null); }
      else if (action === "ask-close") { input.value = ""; show(null); }
      else if (action === "ask-copy") copyText((r && r.share && r.share.text) || "");
      else if (action === "ask-hear" && r && r.readback) {
        const label = $("span", el);
        say(r.readback.te, r.readback.en, { hi: r.language === "hi-en" ? r.readback.hi : null, kn: r.language === "kn-en" ? r.readback.kn : null, onState: (on) => { label.textContent = on ? "Stop" : "Hear it"; } });
      } else if (action === "save-client" && r) {
        openAddClient({ result: r, onSaved: (c) => go(`#/clients/${encodeURIComponent(c.id)}`) });
      }
    });
    show(r);
    const samples = await loadSamples();
    if (!alive()) return;
    const req = samples.filter((s) => s.kind === "requirement");
    $("[data-samples]", root).innerHTML = req.map((s) => `<button type="button" class="sample-chip" data-action="sample"><span class="tag">${{ en: "EN", "hi-en": "HI-EN", "kn-en": "KN-EN" }[s.language] || "TE-EN"}</span><span>${esc(s.title)}</span></button>`).join("");
  },
};

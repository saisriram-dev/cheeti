// #/voicelab (F06b): try Cheeti's Sarvam voice (speaker, pace, temperature, number
// preprocessing) on one line each in Telugu, Hindi and English; "Use this voice" saves it for
// this broker, so Talk mode and "Hear it" speak with it. Each sample plays from cache after once.

import { api, live } from "../api.js";
import { $, errorState, esc, icon, skeletonCards, toast } from "../ui.js";
import { clearVoiceCache, previewVoice, speakLine, stopSpeaking } from "../voice.js";

const SAMPLES = [
  { lang: "te-en", label: "Telugu", text: "Kondapur లో 2BHK, rent 28 వేలు, advance 56 వేలు. Save చేయనా?",
    caption: "Kondapur lo 2BHK, rent 28 velu, advance 56 velu. Save cheyyana?" },
  { lang: "hi-en", label: "Hindi", text: "Kondapur में 2BHK है, किराया 28 हज़ार. Save करूँ?",
    caption: "Kondapur mein 2BHK hai, kiraya 28 hazaar. Save karun?" },
  { lang: "en", label: "English", text: "2BHK in Kondapur, rent 28,000, deposit 56,000. Shall I save it?",
    caption: "2BHK in Kondapur, rent 28,000, deposit 56,000. Shall I save it?" },
];

let player = null;

function stopPlayer() {
  if (player) { try { player.pause(); } catch (_) { /* gone */ } }
  player = null;
}

function formHTML(data) {
  const v = data.voice;
  const [pMin, pMax] = data.pace_range;
  const [tMin, tMax] = data.temperature_range;
  return `
    ${data.live ? "" : `<div class="guide mt-4" role="note"><p class="eyebrow">Demo mode</p>
      <p class="guide-say">Sarvam voice needs live mode (Sarvam key). Play uses this device's voice for now.</p></div>`}
    <section class="card card-pad mt-4" aria-label="Samples">
      <ul class="space-y-3">
        ${SAMPLES.map((s, i) => `
          <li class="flex items-start gap-3">
            <button type="button" class="icon-btn flex-none" data-play="${i}" aria-label="Play the ${esc(s.label)} sample">${icon("play", "w-5 h-5")}</button>
            <div class="min-w-0">
              <p class="text-xs font-semibold text-slate-600">${esc(s.label)}</p>
              <p class="text-[15px]">${esc(s.caption)}</p>
            </div>
          </li>`).join("")}
      </ul>
    </section>
    <form class="card card-pad mt-4" data-voice-form>
      <label class="label" for="vl-speaker">Speaker <span class="text-xs font-normal text-slate-600">(${esc(v.model)})</span></label>
      <select id="vl-speaker" class="field">
        ${data.speakers.map((name) => `<option value="${esc(name)}" ${name === v.speaker ? "selected" : ""}>${esc(name)}${name === data.default.speaker ? " (default)" : ""}</option>`).join("")}
      </select>
      <label class="label mt-4" for="vl-pace">Pace <output data-out="pace">${v.pace}</output></label>
      <input id="vl-pace" type="range" class="w-full h-11" min="${pMin}" max="${pMax}" step="0.05" value="${v.pace}">
      <label class="label mt-4" for="vl-temp">Temperature <output data-out="temp">${v.temperature}</output></label>
      <input id="vl-temp" type="range" class="w-full h-11" min="${tMin}" max="${tMax}" step="0.01" value="${v.temperature}">
      <p class="text-xs text-slate-600">Lower = steadier voice. Higher = more expressive, can sound odd.</p>
      <label class="mt-4 flex items-center justify-between gap-3 min-h-[44px]" for="vl-pre">
        <span><span class="label !m-0">Preprocess numbers</span><span class="block text-xs text-slate-600">Sarvam reads numbers and English words out for you</span></span>
        <input id="vl-pre" type="checkbox" role="switch" class="w-6 h-6" ${v.preprocess ? "checked" : ""}>
      </label>
      <p class="form-err" data-err role="alert" hidden></p>
      <button type="submit" class="btn-ink w-full mt-5">${icon("check", "w-4 h-4")} Use this voice</button>
      <p class="mt-2 text-xs text-slate-600" data-saved>${data.saved ? "Your saved voice is shown." : "Showing the default voice."}</p>
    </form>`;
}

export default {
  title: "Voice lab",
  back: "#/more",
  async render({ root, alive }) {
    root.innerHTML = `
      <div class="max-w-xl mx-auto">
        <h1 class="page-title" tabindex="-1" data-page-title>Voice <em>lab</em></h1>
        <p class="mt-1 text-sm text-slate-600">Pick how Cheeti sounds. Talk mode and "Hear it" use your choice.</p>
        <div data-body>${skeletonCards(2, "h-40")}</div>
      </div>`;
    const body = $("[data-body]", root);

    async function load() {
      const res = await api("/api/voice");
      if (!alive()) return;
      if (!res.ok) {
        body.innerHTML = errorState(res.error, { extra: '<button type="button" class="btn-solid mt-4" data-action="retry">Retry</button>' });
        return;
      }
      body.innerHTML = formHTML(res.data);
    }

    const overrides = () => ({
      speaker: $("#vl-speaker", root).value,
      pace: Number($("#vl-pace", root).value),
      temperature: Number($("#vl-temp", root).value),
      preprocess: $("#vl-pre", root).checked,
    });

    async function play(index, button) {
      const sample = SAMPLES[index];
      stopPlayer();
      stopSpeaking();
      if (!live()) { speakLine(sample.text, sample.lang, SAMPLES[2].text); return; }
      button.disabled = true;
      const res = await previewVoice(sample.text, sample.lang, overrides());
      button.disabled = false;
      if (!alive()) return;
      if (!res.ok) {
        toast("Sarvam voice isn't available right now — using the device voice");
        speakLine(sample.text, sample.lang, SAMPLES[2].text);
        return;
      }
      player = new Audio(res.url);
      player.play().catch(() => toast("Tap Play again"));
    }

    root.addEventListener("input", (event) => {
      if (event.target.id === "vl-pace") $('[data-out="pace"]', root).textContent = event.target.value;
      if (event.target.id === "vl-temp") $('[data-out="temp"]', root).textContent = event.target.value;
    });
    root.addEventListener("click", (event) => {
      const playBtn = event.target.closest("[data-play]");
      if (playBtn) { play(Number(playBtn.dataset.play), playBtn); return; }
      if (event.target.closest('[data-action="retry"]')) { body.innerHTML = skeletonCards(2, "h-40"); load(); }
    });
    root.addEventListener("submit", async (event) => {
      if (!event.target.matches("[data-voice-form]")) return;
      event.preventDefault();
      const err = $("[data-err]", root);
      const res = await api("/api/voice", { method: "PUT", body: overrides() });
      if (!alive()) return;
      if (!res.ok) { err.textContent = res.error; err.hidden = false; return; }
      err.hidden = true;
      clearVoiceCache();
      $("[data-saved]", root).textContent = "Saved. Talk mode and Hear it now use this voice.";
      toast("Cheeti will talk in this voice");
    });

    await load();
    return () => { stopPlayer(); };
  },
};

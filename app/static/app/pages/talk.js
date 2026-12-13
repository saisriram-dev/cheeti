// #/talk: Talk mode. A full-screen "night" panel with ONE flexible way to talk: speak or type
// at any moment, in Telugu, English or any mix. Cheeti speaks, then listens by itself, turn after
// turn, until the listing is saved or cancelled. The server works out the language and the
// meaning of every reply, and asks again (with an example) when it didn't understand.
// Captions are romanized; the voice gets the `voice` text (Telugu script).

import { api, app, live } from "../api.js";
import { fillRings, okCheck } from "../components/kit.js";
import { matchRow } from "../components/result.js";
import { canMeterAlongside, startMeter } from "../lib/meter.js";
import { $, display, esc, fillBars, icon, reducedMotion, toast } from "../ui.js";
import { VOICE_ERRORS, canListen, listenTurn, speakLine, stopSpeaking, stopTurn } from "../voice.js";

const CHIP_FIELDS = ["bhk", "locality", "rent", "price", "deposit", "parking", "tenant", "furnishing",
  "floor", "area_sqft", "available_from"];
const CHIP_LABEL = { bhk: "BHK", locality: "Locality", rent: "Rent", price: "Price" };
const WORD = { te: "te", "te-en": "te", "hi-en": "hi", hi: "hi", "kn-en": "kn", kn: "kn" };
const QUIET = [VOICE_ERRORS.empty, VOICE_ERRORS["no-speech"]];   // nothing heard: not an error

/** The line for the broker's language: te-en -> te, hi-en -> hi, kn-en -> kn, else en. */
function lineFor(say, language) {
  const key = WORD[language] || "en";
  return (say && (say[key] || say.en)) || "";
}

function chipsHTML(draft) {
  const byName = Object.fromEntries((draft || []).map((f) => [f.name, f]));
  const sale = byName.deal && byName.deal.value === "sale";
  const names = CHIP_FIELDS.filter((n) => (n === "rent" ? !sale : n === "price" ? sale : true))
    .filter((n) => ["bhk", "locality", "rent", "price"].includes(n) || (byName[n] && byName[n].value !== null && byName[n].value !== undefined));
  return names.map((n) => {
    const f = byName[n] || { name: n, label: CHIP_LABEL[n] || n, value: null };
    const shown = display(n, f.value);
    const ok = shown !== null;
    return `<li class="talk-chip ${ok ? "is-ok" : ""}">${ok ? icon("check", "w-3.5 h-3.5") : ""}<span>${esc(f.label || n)}</span>${ok ? `<b>${esc(shown)}</b>` : ""}</li>`;
  }).join("");
}

function savedHTML(result) {
  const matches = result.matches || [];
  const rows = matches.map((m, i) => matchRow(result, m, i)).join("");
  return `
    <div class="talk-done card card-pad">
      <p class="flex items-center gap-3 font-semibold">${okCheck()} Saved as <span class="id-tag">${esc(result.id)}</span></p>
      <p class="mt-1 text-sm text-slate-600">${matches.length ? `${matches.length} ${matches.length === 1 ? "client fits" : "clients fit"}. Send it on WhatsApp:` : "No clients fit yet. It's in your listings."}</p>
      ${rows ? `<ul class="matches stagger mt-4">${rows}</ul>` : ""}
      <div class="mt-4 grid grid-cols-2 gap-2">
        <a href="#/listings/${esc(result.id)}" class="btn-ink" data-action="open">Open listing</a>
        <button type="button" class="btn-outline" data-action="again">Talk again</button>
      </div>
    </div>`;
}

/** 28 level bars around the orb, each with its own reach so the ring looks like a voice. */
const BARS = Array.from({ length: 28 }, (_, i) => {
  const k = (0.5 + ((i * 7) % 11) / 11).toFixed(2);
  return `<i style="--a:${(i * 360 / 28).toFixed(1)}deg;--k:${k}"></i>`;
}).join("");
const STATE = { speaking: "Speaking", listening: "Listening", thinking: "Thinking", idle: "Ready", waiting: "Ready", saved: "Saved" };

export default {
  title: "Talk mode",
  back: "#/home",
  render({ root: page, alive, go }) {
    // The panel lives on <body>: the page's entry animation (a transform) would trap position: fixed.
    const root = document.createElement("div");
    document.body.appendChild(root);
    page.innerHTML = '<p class="sr-only">Talk mode is open.</p>';
    root.innerHTML = `
      <section class="talk" role="dialog" aria-modal="true" aria-labelledby="talk-title" data-phase="idle">
        <header class="talk-top">
          <a href="#/home" class="talk-x" aria-label="Close Talk mode">${icon("close", "w-6 h-6")}</a>
          <h1 id="talk-title" class="talk-title" tabindex="-1" data-page-title>Talk <em>mode</em></h1>
          <span class="talk-mode" data-mode>${live() ? "Live voice" : "Demo voice"}</span>
        </header>
        <p class="talk-note">Speak or type — Telugu, English or any mix.${live() ? "" : " Telugu voice needs live mode (Sarvam key)."}</p>
        <div class="talk-stage">
          <button type="button" class="talk-orb" data-orb aria-label="Start talking" ${reducedMotion() ? 'data-still="1"' : ""}>
            <span class="talk-bars" aria-hidden="true">${BARS}</span>
            <span class="talk-ring r2" aria-hidden="true"></span>
            <span class="talk-ring" aria-hidden="true"></span>
            <span class="talk-orb-core" aria-hidden="true"></span>
          </button>
          <p class="talk-state" data-state aria-hidden="true">Ready</p>
          <p class="talk-status" data-status aria-live="polite">Tap the circle to start</p>
          <div class="talk-caps">
            <div class="talk-cap" data-cap="cheeti" hidden><p class="talk-cap-who">Cheeti says</p><p class="talk-cheeti" data-cheeti aria-live="polite"></p></div>
            <div class="talk-cap is-you" data-cap="you" hidden><p class="talk-cap-who">Cheeti heard</p><p class="talk-you" data-you></p></div>
          </div>
          <div class="talk-error" data-error hidden role="alert"></div>
          <div data-done></div>
        </div>
        <footer class="talk-foot">
          <ul class="talk-chips" data-chips aria-label="Listing so far"></ul>
          <form class="talk-type" data-type>
            <label for="talk-text" class="sr-only">Type your answer, in any language</label>
            <input id="talk-text" class="field" autocomplete="off" enterkeyhint="send" placeholder="Type here… e.g. Kondapur lo 2BHK, rent 28k">
            <button type="submit" class="btn-solid">Send</button>
          </form>
          <div class="talk-bar talk-bar-2">
            <button type="button" class="talk-btn" data-action="stop">${icon("stop", "w-5 h-5")} Stop</button>
            <button type="button" class="talk-btn" data-action="again">${icon("retry", "w-5 h-5")} Start over</button>
          </div>
        </footer>
      </section>`;

    const panel = $(".talk", root);
    const orb = $("[data-orb]", root);
    const input = $("#talk-text", root);
    const el = (name) => $(`[data-${name}]`, root);
    const s = { sid: null, language: "en", state: "idle", listener: null, ended: false, busy: false, last: null, seq: 0 };
    const typing = () => document.activeElement === input || input.value.trim() !== "";
    document.body.classList.add("talk-open");
    $("#talk-title", root).focus({ preventScroll: true });

    let meter = null;   // desktop + browser voice: the orb's own mic level
    function phase(name, status) {
      panel.dataset.phase = name;
      el("state").textContent = STATE[name] || "Ready";
      if (name !== "listening" && meter) { meter(); meter = null; }
      if (status !== undefined) el("status").textContent = status;
      const labels = { speaking: "Cheeti is talking. Tap to interrupt and answer",
        listening: "Listening. Tap to send now", thinking: "Working on it", idle: "Tap to speak" };
      orb.setAttribute("aria-label", labels[name] || "Talk");
    }
    function level(v) { orb.style.setProperty("--lv", String(v.toFixed ? v.toFixed(3) : v)); }
    /** A caption bubble: Cheeti's line or what Cheeti heard (hidden while empty). */
    function cap(name, text) {
      el(name).textContent = text || "";
      $(`[data-cap="${name}"]`, root).hidden = !text;
    }
    function showError(message) {
      const box = el("error");
      box.hidden = !message;
      box.innerHTML = message ? `<p>${esc(message)}</p><button type="button" class="btn-solid btn-sm mt-3" data-action="retry">${icon("retry", "w-4 h-4")} Retry</button>` : "";
    }
    function waitForAnswer(status = "Tap the circle to speak, or type below") {
      phase("idle", status);
    }

    async function begin() {
      if (s.busy) return;
      stopAllTalk();
      s.busy = true;
      s.ended = false;
      s.sid = null;
      showError("");
      el("done").innerHTML = "";
      el("chips").innerHTML = "";
      cap("you", "");
      el("type").hidden = false;
      panel.classList.remove("is-saved", "is-ended");
      phase("thinking", "Starting…");
      const res = await api("/api/talk/start", { method: "POST", body: { kind: "listing" } });
      s.busy = false;
      if (!alive()) return;
      if (!res.ok) { phase("idle", ""); showError(res.error); s.last = "start"; return; }
      s.sid = res.data.session_id;
      step({ ...res.data, draft: [] });
    }

    async function step(data) {
      if (!alive() || s.ended) return;
      const seq = ++s.seq;
      s.state = data.state;
      if (data.language) s.language = data.language;
      const line = lineFor(data.say, s.language);                 // romanized caption
      const spoken = lineFor(data.voice || data.say, s.language);   // Telugu script for the voice
      const fallback = (data.voice || data.say || {}).en || line;   // no voice for that language -> English
      const talkNow = () => speakLine(spoken, s.language, fallback);
      cap("cheeti", line);
      if (data.draft) el("chips").innerHTML = chipsHTML(data.draft);
      if (data.state === "saved" && data.result) {
        app.results.set(data.result.id, { ...data.result, via: "talk" });
        panel.classList.add("is-saved");
        el("done").innerHTML = savedHTML(data.result);
        fillBars(el("done"));
        fillRings(el("done"));
        el("type").hidden = true;
        s.ended = true;
        phase("saved", "Saved");
        talkNow();
        return;
      }
      if (data.state === "cancelled") {
        endTalk(line);
        talkNow();
        return;
      }
      phase("speaking", "Cheeti is talking…");
      await talkNow();
      if (!alive() || s.ended || seq !== s.seq) return;
      if (typing() || !canListen()) waitForAnswer(canListen() ? "Type your answer, or tap the circle to speak" : "Type your answer below");
      else listen();
    }

    function listen() {
      if (!alive() || s.ended || !s.sid) return;
      if (!canListen()) { waitForAnswer("Voice needs Chrome or Edge here — type your answer below"); input.focus(); return; }
      showError("");
      cap("you", "");
      phase("listening", "Listening… speak or type");
      if (!live() && canMeterAlongside() && !reducedMotion()) meter = startMeter(level);   // the real mic level
      s.listener = listenTurn({
        onInterim: (text) => { if (text) cap("you", text); },
        onLevel: (v) => { if (!meter) level(v); },
        onPhase: (p) => { if (p === "sending") phase("thinking", "Got it…"); },
        onText: (en, original, code) => send(en, original, code, "speech"),
        onError: (message) => {
          s.listener = null;
          if (!alive() || s.ended) return;
          if (QUIET.includes(message)) { waitForAnswer("Didn't hear you — tap the circle to speak, or type"); return; }
          phase("idle", "");
          s.last = "listen";
          showError(message);
        },
      });
    }

    async function send(en, original, code = null, source = undefined) {
      s.listener = null;
      if (!alive() || s.ended || !s.sid) return;
      showError("");
      cap("you", original || en);
      phase("thinking", "Got it…");
      const res = await api("/api/talk/turn", { method: "POST", body: {
        session_id: s.sid, text_en: en, text_original: original, language_code: code || undefined, source,
      } });
      if (!alive() || s.ended) return;
      if (!res.ok) {
        if (res.status === 404 || res.status === 409) { endTalk("This talk ended. Start a new one."); return; }
        phase("idle", "");
        s.last = { en, original, code, source };
        showError(res.error);
        return;
      }
      step(res.data);
    }

    function endTalk(line) {
      s.ended = true;
      stopTurn();
      if (s.listener) { s.listener.cancel(); s.listener = null; }
      panel.classList.add("is-ended");
      phase("idle", "Nothing saved");
      if (line) cap("cheeti", line);
      el("type").hidden = true;
      el("done").innerHTML = `<div class="grid grid-cols-2 gap-2 mt-2">
          <button type="button" class="btn-solid" data-action="again">Talk again</button>
          <a href="#/home" class="talk-btn justify-center">Back to Home</a></div>`;
    }

    function stopAllTalk() {
      if (meter) { meter(); meter = null; }
      stopSpeaking();
      stopTurn();
      if (s.listener) { s.listener.cancel(); s.listener = null; }
    }

    // The circle: start / interrupt Cheeti / send now / speak again.
    orb.addEventListener("click", () => {
      if (s.ended) return;
      if (!s.sid) { begin(); return; }
      const now = panel.dataset.phase;
      if (now === "speaking") { stopSpeaking(); input.blur(); return; }   // step() then listens
      if (now === "listening" && s.listener) { s.listener.stop(); return; }
      if (now === "idle") { input.blur(); listen(); }
    });

    // Typing at any moment: the mic steps aside so a half-heard answer never gets sent.
    input.addEventListener("focus", () => {
      if (panel.dataset.phase === "listening" || panel.dataset.phase === "speaking") {
        stopAllTalk();
        waitForAnswer("Type your answer, or tap the circle to speak");
      }
    });
    el("type").addEventListener("submit", (event) => {
      event.preventDefault();
      const text = input.value.trim();
      if (!text) { toast("Type your answer first"); return; }
      if (s.ended) { toast("Tap Talk again to start a new one"); return; }
      if (!s.sid) { toast("Starting… try again in a second"); begin(); return; }
      input.value = "";
      input.blur();
      stopAllTalk();
      send(text, text);
    });

    root.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-action]");
      if (!btn) return;
      const action = btn.dataset.action;
      if (action === "stop") {
        if (s.ended || !s.sid) { go("#/home"); return; }
        stopAllTalk();
        endTalk("Stopped. Nothing was saved.");
      } else if (action === "again") {
        begin();
      } else if (action === "retry") {
        showError("");
        if (s.last === "start" || !s.sid) begin();
        else if (s.last && s.last.en) send(s.last.en, s.last.original, s.last.code, s.last.source);
        else listen();
      }
    });

    // Opened by a tap (Home's Talk mode button): start at once. Opened cold: wait for a tap.
    const tapped = navigator.userActivation ? navigator.userActivation.hasBeenActive : false;
    if (tapped) begin(); else phase("idle", "Tap the circle to start");

    return () => {
      s.ended = true;
      stopAllTalk();
      document.body.classList.remove("talk-open");
      root.remove();
    };
  },
};

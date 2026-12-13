// #/long: Long recording (up to 5 min). Record now (timer, pause, auto-stop at 5:00) or upload a
// voice note (WhatsApp .opus/.ogg, .m4a, .mp3, .wav, .webm). The server hears it chunk by chunk and
// splits it into one card per flat / client requirement: "1 recording → 3 listings + 1 client".
// Self-contained: its own recorder and its own stylesheet (long.css), nothing shared is changed.

import { api, app, live } from "../api.js";
import { clientNeed, listingCard } from "../components/cards.js";
import { $, esc, icon, toast } from "../ui.js";
import { canRecord, stopAll } from "../voice.js";

const MAX_S = 300;
const MAX_BYTES = 25 * 1024 * 1024;
const ACCEPT = ".m4a,.mp3,.ogg,.opus,.wav,.webm,.aac,.mp4,audio/*";
const NEEDS_KEY = "Long recordings need the Sarvam key — try the sample";
const POLL_MS = 700;
const STEPS = [["upload", "Uploading"], ["listen", "Listening"], ["read", "Reading"], ["match", "Matching"]];

function loadCss() {
  if (document.querySelector("link[data-long-css]")) return;
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = "/static/app/long.css";
  link.dataset.longCss = "1";
  document.head.append(link);
}

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

function pickType() {
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  const ok = window.MediaRecorder && typeof MediaRecorder.isTypeSupported === "function";
  return ok ? (types.find((t) => MediaRecorder.isTypeSupported(t)) || "") : "";
}

/** Length of an audio file in seconds (null if the browser can't tell, e.g. some .opus files). */
function fileSeconds(file) {
  return new Promise((resolve) => {
    const el = document.createElement("audio");
    const url = URL.createObjectURL(file);
    const done = (v) => { URL.revokeObjectURL(url); resolve(v); };
    const timer = setTimeout(() => done(null), 4000);
    el.preload = "metadata";
    el.onloadedmetadata = () => { clearTimeout(timer); done(Number.isFinite(el.duration) ? el.duration : null); };
    el.onerror = () => { clearTimeout(timer); done(null); };
    el.src = url;
  });
}

function itemHTML(r, i) {
  const unsure = r.split_check ? `<p class="lr-flag">${icon("bell", "w-4 h-4 flex-none")} ${esc(r.split_check)}</p>` : "";
  if (r.error) {
    return `<li class="lr-item lr-unsure"><p class="lr-flag">${icon("lock", "w-4 h-4 flex-none")} Plan limit: this flat wasn't saved. <a href="#/plans" class="underline">See plans</a></p>
      <p class="lr-said">${esc(r.transcript_en || "")}</p></li>`;
  }
  const n = (r.matches || []).length;
  if (r.kind === "requirement") {
    const req = r.requirement || {};
    let need = "";
    try { need = clientNeed(req); } catch (_) { need = ""; }
    return `<li class="lr-item${r.split_check ? " lr-unsure" : ""}">
      <button type="button" class="lr-req" data-req="${i}" aria-label="Client requirement${req.name ? ` for ${esc(req.name)}` : ""}: ${n} flats fit. Open it.">
        <span class="lr-kind">${icon("user", "w-4 h-4")} Client requirement</span>
        <b class="block mt-1">${esc(req.name || "New client")}</b>
        <span class="block text-sm">${esc(need)}</span>
        <span class="lr-meta">${esc(plural(n, "flat"))} fit · open to save the client and send</span>
      </button>${unsure}</li>`;
  }
  return `<li class="lr-item${r.split_check ? " lr-unsure" : ""}" data-open="${esc(r.id)}">
    <ul class="lr-one">${listingCard(r.listing)}</ul>
    <p class="lr-meta">${esc(plural(n, "matching client"))} · open to fix by voice and send</p>${unsure}</li>`;
}

function resultHTML(res) {
  const items = res.items || [];
  const unsure = res.unsure ? `<p class="lr-flag">${icon("bell", "w-4 h-4 flex-none")} ${esc(plural(res.unsure, "card"))} marked amber: we weren't sure where one flat ends and the next begins, so we kept it together. Check it.</p>` : "";
  return `<section class="card card-pad lr-result" aria-labelledby="lr-sum" tabindex="-1" data-result>
      <p class="eyebrow">${res.demo ? "Long recording (demo)" : `Done · ${esc(plural(res.chunks || 1, "chunk"))} heard`}</p>
      <h2 id="lr-sum" class="card-title">${esc(res.summary)}</h2>
      ${unsure}
      <ul class="lr-items">${items.map(itemHTML).join("")}</ul>
      <details class="lr-heard"><summary>What Cheeti heard</summary><p>${esc(res.transcript_en || "")}</p></details>
      <div class="row-btns mt-3"><button type="button" class="btn-outline btn-sm" data-action="again">${icon("mic", "w-4 h-4")} Another long recording</button></div>
    </section>`;
}

export default {
  title: "Long recording",
  async render({ root, go, alive }) {
    loadCss();
    const keyed = live();
    let rec = null;        // {recorder, stream, parts, elapsed, last, timer, paused}
    let pollTimer = null;
    let xhr = null;
    let lastBlob = null;   // kept in this tab's memory only, for Retry
    let result = null;

    root.innerHTML = `
      <div class="page-head">
        <div>
          <h1 class="page-title" tabindex="-1" data-page-title>Long <em>recording</em></h1>
          <p class="page-sub">Up to 5 minutes. Walk through a building, describe every flat and client in one go: Cheeti makes one card each.</p>
        </div>
      </div>
      <section class="card card-pad lr-card mt-4" aria-label="Record or upload a long recording" data-pick>
        <div class="lr-actions">
          <button type="button" class="btn-solid lr-big" data-action="record" ${keyed ? "" : 'aria-disabled="true"'}>${icon("mic", "w-5 h-5")} Record now</button>
          <button type="button" class="btn-outline lr-big" data-action="upload" ${keyed ? "" : 'aria-disabled="true"'}>${icon("upload", "w-5 h-5")} Upload a voice note</button>
          <input type="file" accept="${ACCEPT}" class="sr-only" tabindex="-1" aria-hidden="true" data-file>
        </div>
        <p class="hint mt-2">.m4a .mp3 .ogg .opus .wav .webm · WhatsApp voice notes work · max 5 min / 25 MB</p>
        ${keyed ? "" : `<p class="lr-flag mt-3" role="note">${icon("lock", "w-4 h-4 flex-none")} ${esc(NEEDS_KEY)}.</p>`}
        <div class="lr-sample mt-3">
          <button type="button" class="btn-ink btn-sm" data-action="sample">${icon("play", "w-4 h-4")} Long recording (demo)</button>
          <span class="hint">Telugu-English · 3 flats + 1 client</span>
        </div>
      </section>
      <section class="card card-pad lr-card mt-4" aria-label="Recording" data-rec hidden>
        <p class="lr-timer font-num" aria-live="off"><b data-clock>0:00</b> <span>/ 5:00</span></p>
        <div class="lr-bar" aria-hidden="true"><i data-rec-bar></i></div>
        <p class="sr-only" role="status" aria-live="polite" data-rec-say></p>
        <div class="row-btns mt-3">
          <button type="button" class="btn-outline" data-action="pause" aria-pressed="false">Pause</button>
          <button type="button" class="btn-solid" data-action="stop">${icon("stop", "w-4 h-4")} Stop and read</button>
          <button type="button" class="btn-ghost" data-action="cancel">Cancel</button>
        </div>
      </section>
      <section class="card card-pad lr-card mt-4" aria-label="Progress" data-progress hidden>
        <ol class="lr-steps">${STEPS.map(([k, t]) => `<li data-step="${k}">${t}</li>`).join("")}</ol>
        <div class="lr-bar" aria-hidden="true"><i data-bar></i></div>
        <p class="progress-line" role="status" aria-live="polite" data-line></p>
        <div data-fail hidden></div>
      </section>
      <div class="mt-4" data-out></div>`;

    const show = (name, on) => { $(`[data-${name}]`, root).hidden = !on; };

    function stage(key, text, pct) {
      show("progress", true);
      const idx = STEPS.findIndex(([k]) => k === key);
      root.querySelectorAll("[data-step]").forEach((li, i) => {
        li.dataset.state = i < idx ? "done" : i === idx ? "now" : "todo";
        if (i === idx) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
      });
      $("[data-line]", root).textContent = text;
      $("[data-bar]", root).style.width = `${Math.max(3, Math.min(100, pct))}%`;
      $("[data-fail]", root).hidden = true;
    }

    function fail(message, retry = true) {
      show("progress", true);
      show("pick", true);
      $("[data-line]", root).textContent = "";
      const box = $("[data-fail]", root);
      box.hidden = false;
      box.innerHTML = `<p class="lr-error" role="alert">${esc(message)}</p>
        <div class="row-btns mt-2">${retry && lastBlob ? '<button type="button" class="btn-outline btn-sm" data-action="retry">Retry</button>' : ""}
        <button type="button" class="btn-ink btn-sm" data-action="sample">Try the sample</button></div>`;
    }

    function done(res) {
      result = res;
      show("progress", false);
      show("pick", false);
      (res.items || []).forEach((r) => { if (r.kind === "listing" && r.id) app.results.set(r.id, { ...r, via: "long recording" }); });
      $("[data-out]", root).innerHTML = resultHTML(res);
      const sec = $("[data-result]", root);
      if (sec) sec.focus();
      toast(res.summary);
    }

    // ---- server: upload (real progress) -> poll the job (chunk k of n -> reading -> matching)

    function poll(id, chunks) {
      let misses = 0;
      const tick = async () => {
        if (!alive()) return;
        const res = await api(`/api/long/${encodeURIComponent(id)}`);
        if (!alive()) return;
        if (!res.ok) {
          if (++misses > 5) { fail(res.error || "Lost touch with Cheeti. Retry."); return; }
          pollTimer = setTimeout(tick, POLL_MS * 2);
          return;
        }
        misses = 0;
        const j = res.data;
        const n = j.chunks || chunks || 1;
        if (j.stage === "listening") stage("listen", `Listening (chunk ${Math.min(j.done + 1, n)} of ${n})…`, 25 + 50 * (j.done / n));
        else if (j.stage === "reading") stage("read", "Reading: finding where each flat starts…", 80);
        else if (j.stage === "matching") stage("match", `Matching ${plural(j.items || 1, "card")} to your clients…`, 90);
        if (j.stage === "done") { lastBlob = null; done(j.result); return; }
        if (j.stage === "error") { fail(j.error || "Couldn't read that recording."); return; }
        pollTimer = setTimeout(tick, POLL_MS);
      };
      tick();
    }

    function send(blob, name) {
      lastBlob = { blob, name };
      $("[data-out]", root).innerHTML = "";
      show("pick", false);
      stage("upload", "Uploading… 0%", 2);
      const form = new FormData();
      form.append("file", blob, name);
      xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/long/start");
      xhr.withCredentials = true;
      xhr.upload.onprogress = (e) => {
        if (!e.lengthComputable) return;
        const pct = Math.round((e.loaded / e.total) * 100);
        stage("upload", pct < 100 ? `Uploading… ${pct}%` : "Uploaded · getting it ready…", pct * 0.22);
      };
      xhr.upload.onload = () => stage("upload", "Uploaded · getting it ready…", 22);
      xhr.onerror = () => fail("Can't reach Cheeti right now. Check your connection and retry.");
      xhr.ontimeout = () => fail("The upload took too long. Check your connection and retry.");
      xhr.timeout = 120000;
      xhr.onload = () => {
        if (!alive()) return;
        let data = null;
        try { data = JSON.parse(xhr.responseText); } catch (_) { data = null; }
        if (xhr.status === 402 && data && data.error === "plan limit") {
          document.dispatchEvent(new CustomEvent("cheeti:limit", { detail: data }));
          fail((data.say && data.say.en) || "Plan limit reached", false);
          return;
        }
        if (xhr.status !== 202 || !data) { fail((data && (data.say || data.error)) || "Couldn't start reading that recording.", xhr.status >= 500); return; }
        stage("listen", `Listening (chunk 1 of ${data.chunks})…`, 25);
        poll(data.id, data.chunks);
      };
      xhr.send(form);
    }

    // ---- recorder (its own MediaRecorder: timer, pause, auto-stop at 5:00)

    function drawClock() {
      if (!rec) return;
      if (!rec.paused) { const now = performance.now(); rec.elapsed += (now - rec.last) / 1000; rec.last = now; }
      const s = Math.min(rec.elapsed, MAX_S);
      $("[data-clock]", root).textContent = clock(s);
      $("[data-rec-bar]", root).style.width = `${(s / MAX_S) * 100}%`;
      if (MAX_S - s <= 10 && MAX_S - s > 9.7) $("[data-rec-say]", root).textContent = "10 seconds left";
      if (s >= MAX_S) finishRec(true);
    }

    function dropRec() {
      if (!rec) return;
      clearInterval(rec.timer);
      rec.stream.getTracks().forEach((t) => t.stop());
      rec = null;
      show("rec", false);
    }

    async function startRec() {
      if (!canRecord() || !window.isSecureContext) { toast("Recording needs the app over https on this phone. Upload a voice note instead."); return; }
      stopAll();
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      } catch (_) {
        toast("Cheeti can't use the mic. Allow it in the browser, or upload a voice note.");
        return;
      }
      if (!alive()) { stream.getTracks().forEach((t) => t.stop()); return; }
      const type = pickType();
      const recorder = type ? new MediaRecorder(stream, { mimeType: type }) : new MediaRecorder(stream);
      rec = { recorder, stream, parts: [], elapsed: 0, last: performance.now(), paused: false, timer: 0 };
      recorder.ondataavailable = (e) => { if (rec && e.data && e.data.size) rec.parts.push(e.data); };
      recorder.start(1000);
      rec.timer = setInterval(drawClock, 250);
      show("pick", false);
      show("progress", false);
      $("[data-out]", root).innerHTML = "";
      show("rec", true);
      $("[data-rec-say]", root).textContent = "Recording. Up to 5 minutes.";
      $('[data-action="stop"]', root).focus();
    }

    function togglePause(btn) {
      if (!rec) return;
      if (rec.paused) { rec.recorder.resume(); rec.paused = false; rec.last = performance.now(); }
      else { drawClock(); rec.recorder.pause(); rec.paused = true; }
      btn.textContent = rec.paused ? "Resume" : "Pause";
      btn.setAttribute("aria-pressed", String(rec.paused));
      $("[data-rec-say]", root).textContent = rec.paused ? "Paused" : "Recording";
    }

    function finishRec(auto = false) {
      if (!rec) return;
      const r = rec;
      clearInterval(r.timer);
      r.recorder.onstop = () => {
        const type = r.recorder.mimeType || (r.parts[0] && r.parts[0].type) || "audio/webm";
        const blob = new Blob(r.parts, { type });
        const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
        r.stream.getTracks().forEach((t) => t.stop());
        if (!alive()) return;
        if (auto) toast("5 minutes reached: recording stopped");
        if (!blob.size) { fail("That recording was empty. Try again.", false); return; }
        send(blob, `long-recording.${ext}`);
      };
      rec = null;
      show("rec", false);
      try { r.recorder.stop(); } catch (_) { r.stream.getTracks().forEach((t) => t.stop()); }
    }

    // ---- upload a file

    async function pickedFile(file) {
      if (!file) return;
      if (file.size > MAX_BYTES) { toast("That file is over 25 MB. Long recordings can be up to 5 minutes."); return; }
      const seconds = await fileSeconds(file);
      if (!alive()) return;
      if (seconds && seconds > MAX_S + 1) {
        toast(`That voice note is ${clock(seconds)} long. Long recordings can be up to 5 minutes — send a shorter one.`);
        return;
      }
      send(file, file.name || "voice-note");
    }

    async function runSample() {
      $("[data-out]", root).innerHTML = "";
      show("pick", false);
      stage("read", "Reading the saved transcript: finding where each flat starts…", 60);
      const res = await api("/api/long/sample", { method: "POST" });
      if (!alive()) return;
      if (!res.ok) { fail(res.error, false); return; }
      stage("match", "Matching to your clients…", 90);
      done(res.data);
    }

    $("[data-file]", root).addEventListener("change", (e) => { const f = e.target.files && e.target.files[0]; e.target.value = ""; pickedFile(f); });

    root.addEventListener("click", (event) => {
      const req = event.target.closest("[data-req]");
      if (req && result) { app.ask = result.items[Number(req.dataset.req)]; go("#/ask"); return; }
      const el = event.target.closest("[data-action]");
      if (!el) return;
      const a = el.dataset.action;
      if ((a === "record" || a === "upload") && !keyed) { toast(NEEDS_KEY); return; }
      if (a === "record") startRec();
      else if (a === "upload") $("[data-file]", root).click();
      else if (a === "pause") togglePause(el);
      else if (a === "stop") finishRec(false);
      else if (a === "cancel") { dropRec(); show("pick", true); toast("Recording discarded"); }
      else if (a === "sample") runSample();
      else if (a === "retry" && lastBlob) send(lastBlob.blob, lastBlob.name);
      else if (a === "again") { result = null; $("[data-out]", root).innerHTML = ""; show("pick", true); }
    });

    return () => {
      clearTimeout(pollTimer);
      if (xhr && xhr.readyState !== 4) xhr.abort();
      dropRec();
      lastBlob = null;
    };
  },
};

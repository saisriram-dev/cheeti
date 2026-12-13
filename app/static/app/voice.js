// Voice in + voice out, ported from the classic page.
// In: live mode (Sarvam key) records with MediaRecorder and hands back a Blob;
//     demo mode uses browser SpeechRecognition (en-IN) and hands back text.
// Out: Sarvam read-back (/api/tts, Telugu then English) in live mode, the device voice otherwise.
// Audio is never stored: blobs live only in this tab's memory.

import { api, friendly, live } from "./api.js";
import { toast } from "./ui.js";

const MAX_LISTEN_MS = 20000;       // browser voice always stops after 20 s
const SILENCE_MS = 2000;           // ... or after 2 s of silence once something was said
const MAX_RESTARTS = 1;
const STOP_GRACE_MS = 1500;
const LIVE_MAX_MS = 60000;         // a live recording always stops (and sends) after 60 s
const MIN_NOTE_MS = 600;
export const VOICE_UPLOAD_MS = 30000;
const TTS_TIMEOUT_MS = 20000;

export const VOICE_ERRORS = {
  empty: "Didn't hear anything. Tap the mic and try again.",
  "no-speech": "Didn't hear anything. Tap the mic and try again.",
  "not-allowed": "Allow the microphone (lock icon next to the address).",
  "service-not-allowed": "Allow the microphone (lock icon next to the address).",
  network: "Browser voice needs Chrome + internet. Try Chrome, a sample, or type it.",
  "audio-capture": "No microphone found. Try a sample, or type it.",
  "language-not-supported": "Browser voice needs Chrome + internet. Try Chrome, a sample, or type it.",
  start: "Couldn't start the mic. Try a sample, or type it.",
  busy: "Your microphone is busy in another app. Close it, or try a sample.",
  unsupported: "Voice needs Chrome or Edge here. Type it, or try a sample.",
};
const FATAL = ["not-allowed", "service-not-allowed", "network", "audio-capture", "language-not-supported", "bad-grammar"];

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let current = null;   // the one capture running: {kind: "rec"|"record", ...}

export const canRecord = () => Boolean(window.MediaRecorder && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
export const canListen = () => (live() && canRecord()) || Boolean(Recognition);
export const busy = () => Boolean(current);

/** One-line hint under a mic for this browser + mode. */
export function voiceHint() {
  if (live()) return canRecord() ? "Live · Sarvam voice. Tap, speak, tap again to send." : VOICE_ERRORS.unsupported;
  return Recognition ? "Demo mode · browser voice (English). Add a Sarvam key for Telugu." : VOICE_ERRORS.unsupported;
}

// ------------------------------------------------------------------ capture

/**
 * Start (or stop, if running) a capture.
 * opts: onText(text) | onBlob(blob, name) — live mode calls onBlob when given, else onText after /api/stt;
 *       onState(on), onInterim(text), onError(message), wave (element for level bars).
 */
export function capture(opts) {
  if (current) { stop(current); return; }
  stopSpeaking();
  if (live() && canRecord()) { record(opts); return; }
  if (!Recognition) { opts.onError && opts.onError(VOICE_ERRORS.unsupported); return; }
  listen(opts);
}

/** Stop whatever is running. silent = drop it without sending. */
export function stopAll({ silent = true } = {}) {
  stopTurn();
  if (!current) return;
  if (silent) finish(current, null, { silent: true }); else stop(current);
}

function stop(c) {
  if (c.kind === "rec") stopListening(c); else stopRecording(c);
}

// ---- demo mode: browser speech recognition

function listen(opts) {
  const s = { kind: "rec", opts, recognition: null, final: "", interim: "", error: null, done: false,
    heard: false, restarts: 0, stopping: false, timer: 0, grace: 0, silence: 0 };
  current = s;
  setOn(s, true);
  if (!startRecognition(s)) return;
  s.timer = setTimeout(() => stopListening(s), MAX_LISTEN_MS);
}

function startRecognition(s) {
  try {
    const r = new Recognition();
    r.lang = "en-IN";
    r.continuous = true;
    r.interimResults = true;
    r.maxAlternatives = 1;
    r.onspeechstart = () => bump(s);
    r.onresult = (event) => onResult(s, event);
    r.onerror = (event) => { s.error = event.error; if (FATAL.includes(event.error)) finish(s); };
    r.onend = () => onEnd(s);
    s.recognition = r;
    r.start();
    return true;
  } catch (_) {
    s.error = "start";
    finish(s);
    return false;
  }
}

function onResult(s, event) {
  if (s.done) return;
  let fin = "";
  let inter = "";
  for (let i = 0; i < event.results.length; i += 1) {
    const t = event.results[i][0].transcript;
    if (event.results[i].isFinal) fin += `${t} `; else inter += t;
  }
  s.final = fin;
  s.interim = inter;
  const text = `${fin}${inter}`.trim();
  if (!text) return;
  s.heard = true;
  if (s.opts.onInterim) s.opts.onInterim(text);
  bump(s);
  clearTimeout(s.silence);
  s.silence = setTimeout(() => stopListening(s), SILENCE_MS);
}

function onEnd(s) {
  if (s.done) return;
  if (!s.stopping && !s.heard && s.restarts < MAX_RESTARTS && !FATAL.includes(s.error)) {
    s.restarts += 1;
    s.error = null;
    startRecognition(s);
    return;
  }
  finish(s);
}

function stopListening(s) {
  if (s.done) return;
  s.stopping = true;
  clearTimeout(s.silence);
  try { s.recognition.stop(); } catch (_) { /* already stopped */ }
  clearTimeout(s.grace);
  s.grace = setTimeout(() => finish(s), STOP_GRACE_MS);
}

// ---- live mode: MediaRecorder -> the server (Sarvam)

function pickType() {
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  const ok = window.MediaRecorder && typeof MediaRecorder.isTypeSupported === "function";
  return ok ? (types.find((t) => MediaRecorder.isTypeSupported(t)) || "") : "";
}

function extFor(type) {
  if (/ogg/.test(type)) return "ogg";
  if (/mp4|aac|m4a/.test(type)) return "m4a";
  return "webm";
}

function micError(err) {
  const name = err && err.name;
  if (name === "NotAllowedError" || name === "SecurityError") return VOICE_ERRORS["not-allowed"];
  if (name === "NotFoundError" || name === "OverconstrainedError") return VOICE_ERRORS["audio-capture"];
  if (name === "NotReadableError" || name === "AbortError") return VOICE_ERRORS.busy;
  return VOICE_ERRORS.start;
}

async function record(opts) {
  const r = { kind: "record", opts, stream: null, recorder: null, parts: [], started: 0, done: false, timer: 0, grace: 0, ctx: null, raf: 0 };
  current = r;
  setOn(r, true);
  if (opts.onInterim) opts.onInterim("Starting the mic…");
  try {
    r.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    finish(r, micError(err));
    return;
  }
  if (r.done) { stopTracks(r); return; }
  try {
    const type = pickType();
    r.recorder = type ? new MediaRecorder(r.stream, { mimeType: type }) : new MediaRecorder(r.stream);
    r.recorder.ondataavailable = (event) => { if (event.data && event.data.size) r.parts.push(event.data); };
    r.recorder.onstop = () => finish(r);
    r.recorder.onerror = () => finish(r, VOICE_ERRORS.start);
    r.recorder.start(250);
  } catch (_) {
    finish(r, VOICE_ERRORS.start);
    return;
  }
  r.started = Date.now();
  if (opts.onInterim) opts.onInterim("Recording… tap to stop");
  startLevels(r);
  r.timer = setTimeout(() => stopRecording(r), LIVE_MAX_MS);
}

function stopRecording(r) {
  if (r.done) return;
  if (!r.recorder || r.recorder.state === "inactive") { finish(r, null, { silent: !r.recorder }); return; }
  try { r.recorder.stop(); } catch (_) { finish(r); return; }
  clearTimeout(r.grace);
  r.grace = setTimeout(() => finish(r), STOP_GRACE_MS);
}

function stopTracks(r) {
  if (r.stream) r.stream.getTracks().forEach((t) => { try { t.stop(); } catch (_) { /* stopped */ } });
}

// ---- the ONE way a capture ends

function finish(c, errorMessage = null, { silent = false } = {}) {
  if (c.done) return;
  c.done = true;
  clearTimeout(c.timer);
  clearTimeout(c.grace);
  clearTimeout(c.silence);
  if (current === c) current = null;
  if (c.kind === "rec") {
    const r = c.recognition;
    if (r) {
      r.onspeechstart = null; r.onresult = null; r.onerror = null; r.onend = null;
      try { r.abort(); } catch (_) { /* already stopped */ }
    }
  } else {
    stopLevels(c);
    if (c.recorder) {
      c.recorder.ondataavailable = null; c.recorder.onstop = null; c.recorder.onerror = null;
      try { if (c.recorder.state !== "inactive") c.recorder.stop(); } catch (_) { /* stopped */ }
    }
    stopTracks(c);
  }
  setOn(c, false);
  if (silent) return;
  const { opts } = c;
  const fail = (message) => { if (opts.onError) opts.onError(message); };
  if (errorMessage) { fail(errorMessage); return; }
  if (c.kind === "rec") {
    const text = `${c.final} ${c.interim}`.replace(/\s+/g, " ").trim();
    if (!text) { fail(VOICE_ERRORS[c.error] || VOICE_ERRORS.empty); return; }
    opts.onText(text, text);
    return;
  }
  const type = (c.recorder && c.recorder.mimeType) || (c.parts[0] && c.parts[0].type) || "audio/webm";
  const blob = new Blob(c.parts, { type });
  if (!c.started || Date.now() - c.started < MIN_NOTE_MS || blob.size < 800) { fail(VOICE_ERRORS.empty); return; }
  const name = `voice-note.${extFor(type)}`;
  if (opts.onBlob) { opts.onBlob(blob, name); return; }
  // Sarvam takes ~0.5–1.5 s: say so at once (onReading), not after the words come back.
  if (opts.onReading) opts.onReading(true);
  transcribe(blob, name).then((res) => {
    if (opts.onReading) opts.onReading(false);
    if (!res.ok) { fail(res.error); return; }
    if (!res.text) { fail(VOICE_ERRORS.empty); return; }
    opts.onText(res.text, res.original);
  });
}

/** One recording -> /api/stt -> {ok, text (English), original}. */
export async function transcribe(blob, name) {
  const form = new FormData();
  form.append("file", blob, name);
  const res = await api("/api/stt", { method: "POST", form, timeout: VOICE_UPLOAD_MS });
  if (!res.ok) return { ok: false, error: res.error };
  return { ok: true, text: String(res.data.transcript_en || "").trim(), original: String(res.data.transcript_original || "").trim(),
    code: res.data.language_code || null };
}

/** One recording -> /api/notes (kind listing | requirement) -> the first RESULT. */
export async function sendNote(blob, name, kind = "listing") {
  const form = new FormData();
  form.append("files", blob, name);
  form.append("kind", kind);
  const res = await api("/api/notes", { method: "POST", form, timeout: VOICE_UPLOAD_MS });
  if (!res.ok) return res;
  const list = Array.isArray(res.data) ? res.data : [res.data];
  const first = list.find((x) => x && !x.error);
  if (!first) return { ok: false, error: friendly(list[0] && list[0].error) };
  return { ok: true, data: { ...first, audio_url: URL.createObjectURL(blob) } };
}

// ---- waveform (optional element)

function setOn(c, on) {
  const { opts } = c;
  const box = opts.wave;
  if (box) {
    if (box.children.length !== 28) box.innerHTML = "<span></span>".repeat(28);
    box.classList.toggle("idle", on);
    if (!on) Array.from(box.children).forEach((bar) => bar.style.removeProperty("--lv"));
  }
  if (opts.onState) opts.onState(on);
}

function bump(c) {
  const box = c.opts.wave;
  if (!box || c.done) return;
  box.classList.remove("idle");
  Array.from(box.children).forEach((bar, i) => {
    const centre = 1 - Math.abs(i - 13.5) / 14;
    bar.style.setProperty("--lv", (0.2 + Math.random() * 0.8 * (0.35 + 0.65 * centre)).toFixed(3));
  });
  clearTimeout(c.settle);
  c.settle = setTimeout(() => { if (current === c) box.classList.add("idle"); }, 350);
}

function startLevels(r) {
  const box = r.opts.wave;
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!box || !Ctx || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  try {
    const ctx = new Ctx();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 64;
    ctx.createMediaStreamSource(r.stream).connect(analyser);
    const data = new Uint8Array(analyser.frequencyBinCount);
    box.classList.remove("idle");
    r.ctx = ctx;
    const draw = () => {
      if (current !== r) return;
      analyser.getByteFrequencyData(data);
      Array.from(box.children).forEach((bar, i) => bar.style.setProperty("--lv", (0.14 + (data[i % data.length] / 255) * 0.86).toFixed(3)));
      r.raf = requestAnimationFrame(draw);
    };
    draw();
  } catch (_) { /* no waveform: fine */ }
}

function stopLevels(r) {
  cancelAnimationFrame(r.raf);
  if (r.ctx) { try { r.ctx.close(); } catch (_) { /* closed */ } }
  r.ctx = null;
}

// ------------------------------------------------------------------ voice out

const ttsUrls = new Map();   // "voice|te|text" -> object URL of the WAV
let voiceVersion = 0;        // bumps when the broker picks a new voice (voice lab)

/** Forget cached read-backs: the next one is fetched in the newly chosen voice. */
export function clearVoiceCache() {
  ttsUrls.forEach((url) => { try { URL.revokeObjectURL(url); } catch (_) { /* gone */ } });
  ttsUrls.clear();
  voiceVersion += 1;
}
let player = null;
let speaking = null;         // {onState} of the current read-back

export function stopSpeaking() {
  if (player) { try { player.pause(); } catch (_) { /* gone */ } }
  player = null;
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  if (speaking) { const s = speaking; speaking = null; if (s.onState) s.onState(false); }
}

export const isSpeaking = () => Boolean(speaking);

async function ttsUrl(text, language, overrides = null) {
  const key = `${voiceVersion}|${JSON.stringify(overrides || {})}|${language}|${text}`;
  if (ttsUrls.has(key)) return ttsUrls.get(key);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TTS_TIMEOUT_MS);
  try {
    const res = await fetch("/api/tts", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, language, ...(overrides || {}) }), signal: controller.signal,
    });
    if (!res.ok || !(res.headers.get("content-type") || "").startsWith("audio/")) return null;
    const url = URL.createObjectURL(await res.blob());
    ttsUrls.set(key, url);
    return url;
  } catch (_) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function deviceSay(text, s) {
  if (!("speechSynthesis" in window)) { toast("Voice playback isn't available in this browser"); return false; }
  const synth = window.speechSynthesis;
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = "en-IN";
  const voices = synth.getVoices();
  const voice = voices.find((v) => v.lang === "en-IN") || voices.find((v) => /^en/.test(v.lang));
  if (voice) utter.voice = voice;
  utter.rate = 0.98;
  utter.onend = () => { if (speaking === s) stopSpeaking(); };
  utter.onerror = () => { if (speaking === s) stopSpeaking(); };
  synth.speak(utter);
  return true;
}

/**
 * Read a text aloud; tapping again stops it. Live: Sarvam Telugu, then English, then the device.
 * Demo: the device voice (English). onState(on) keeps a button's label in step.
 */
export async function say(te, en, { onState = null, hi = null, kn = null } = {}) {
  if (speaking) { stopSpeaking(); return; }
  stopAll();
  document.querySelectorAll("audio").forEach((a) => { try { a.pause(); } catch (_) { /* gone */ } });
  const s = { onState };
  speaking = s;
  if (onState) onState(true);
  if (live()) {
    const first = hi ? [hi, "hi"] : kn ? [kn, "kn"] : [te, "te"];   // hi-en / kn-en notes: their own language
    for (const [text, language] of [first, [en, "en"]].filter(([t]) => t && String(t).trim())) {
      const url = await ttsUrl(text, language);
      if (speaking !== s) return;
      if (!url) continue;
      const audio = new Audio(url);
      player = audio;
      audio.onended = () => { if (speaking === s) stopSpeaking(); };
      try {
        await audio.play();
        return;
      } catch (err) {
        if (err && err.name === "NotAllowedError") { toast("Tap again to play"); stopSpeaking(); return; }
      }
    }
    if (speaking !== s) return;
    toast("Sarvam voice isn't available — using the device voice");
  }
  if (!deviceSay(en || te, s)) stopSpeaking();
}

// ------------------------------------------------------------------ Talk mode (F06)
// Hands-free turns: speakLine() resolves when Cheeti stops talking; listenTurn() hears one
// answer and ends by itself (browser: 1.5 s quiet; live: 1.2 s quiet measured by WebAudio).

const TURN_MAX_MS = 15000;          // one answer is never longer than 15 s
const TURN_NOTHING_MS = 9000;       // nobody spoke at all: give up after 9 s
const TURN_QUIET_MS = 1200;         // live: stop after 1.2 s of quiet once speech started
const TURN_REC_QUIET_MS = 1500;     // browser voice: its results arrive a little late
const NOISE_MS = 300;               // live: measure the room for the first 300 ms
let turn = null;                    // the one Talk-mode capture running

const TTS_LANG = { "te-en": "te", te: "te", "hi-en": "hi", hi: "hi", "kn-en": "kn", kn: "kn", en: "en" };   // /api/tts languages
const DEVICE_LANG = { "te-en": "te-IN", te: "te-IN", "hi-en": "hi-IN", hi: "hi-IN", "kn-en": "kn-IN", kn: "kn-IN" };

/** Does this device have a voice for `language` ("te-en", "hi-en", "en")? */
export function hasDeviceVoice(language) {
  if (!("speechSynthesis" in window)) return false;
  const want = DEVICE_LANG[language];
  if (!want) return true;
  return window.speechSynthesis.getVoices().some((v) => v.lang === want || v.lang.replace("_", "-") === want);
}

/** One sample through /api/tts with voice-lab overrides -> {ok, url} or {ok: false, error}. */
export async function previewVoice(text, language, overrides) {
  const url = await ttsUrl(text, TTS_LANG[language] || "en", overrides);
  return url ? { ok: true, url } : { ok: false };
}

/**
 * Speak one line; resolves (never rejects) when it has finished or was stopped.
 * Live: Sarvam in the broker's saved voice. Any TTS trouble -> the device voice: in `language`
 * if the device has one, else the English line `fallback`.
 */
export function speakLine(text, language = "en", fallback = "") {
  stopTurn();
  stopSpeaking();
  return new Promise((resolve) => {
    const s = { onState: (on) => { if (!on) resolve(); } };
    speaking = s;
    (async () => {
      const ttsLang = TTS_LANG[language];
      if (live() && ttsLang) {
        const url = await ttsUrl(text, ttsLang);
        if (speaking !== s) return;
        if (url) {
          const audio = new Audio(url);
          player = audio;
          audio.onended = () => { if (speaking === s) stopSpeaking(); };
          audio.onerror = () => { if (speaking === s) stopSpeaking(); };
          try { await audio.play(); return; } catch (_) { player = null; /* fall back to the device */ }
        }
      }
      if (speaking !== s) return;
      const native = hasDeviceVoice(language);
      const spoken = native ? text : (fallback || text);
      if (!deviceLine(spoken, native ? (DEVICE_LANG[language] || "en-IN") : "en-IN", s)) stopSpeaking();
    })();
  });
}

function deviceLine(text, lang, s) {
  if (!("speechSynthesis" in window)) return false;
  const synth = window.speechSynthesis;
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = lang;
  const voices = synth.getVoices();
  const voice = voices.find((v) => v.lang === lang) || voices.find((v) => v.lang === "en-IN") || voices.find((v) => /^en/.test(v.lang));
  if (voice) utter.voice = voice;
  utter.rate = 1;
  const done = () => { clearTimeout(s.safety); if (speaking === s) stopSpeaking(); };
  utter.onend = done;
  utter.onerror = done;
  s.safety = setTimeout(done, 4000 + text.length * 110);   // some browsers never fire onend
  synth.speak(utter);
  return true;
}

/**
 * Hear one answer. opts: onText(en, original), onError(message), onInterim(text),
 * onLevel(0..1), onPhase("listening"|"sending"), hold (true = no auto-stop; call stop()).
 * Returns {stop(), cancel()}: stop sends what was heard, cancel drops it.
 */
export function listenTurn(opts) {
  stopTurn();
  stopAll();
  stopSpeaking();
  const t = { opts, done: false, timers: [], cancel: () => endTurn(t, { silent: true }) };
  turn = t;
  if (live() && canRecord()) recordTurn(t);
  else if (Recognition) recognizeTurn(t);
  else { endTurn(t, { error: VOICE_ERRORS.unsupported }); }
  return { stop: () => softStop(t), cancel: t.cancel };
}

/** Drop the Talk-mode capture without sending (page closed, Stop pressed). */
export function stopTurn() {
  if (turn) endTurn(turn, { silent: true });
}

function later(t, ms, fn) { t.timers.push(setTimeout(fn, ms)); }

function softStop(t) {
  if (t.done) return;
  if (t.kind === "rec") {
    t.stopping = true;
    try { t.recognition.stop(); } catch (_) { /* stopped */ }
    later(t, STOP_GRACE_MS, () => endTurn(t));
  } else if (t.recorder && t.recorder.state !== "inactive") {
    try { t.recorder.stop(); } catch (_) { endTurn(t); }
    later(t, STOP_GRACE_MS, () => endTurn(t));
  } else {
    endTurn(t, { error: VOICE_ERRORS.empty });
  }
}

function recognizeTurn(t) {
  t.kind = "rec";
  t.final = "";
  t.interim = "";
  try {
    const r = new Recognition();
    r.lang = "en-IN";
    r.continuous = true;
    r.interimResults = true;
    r.onresult = (event) => {
      let fin = "";
      let inter = "";
      for (let i = 0; i < event.results.length; i += 1) {
        const text = event.results[i][0].transcript;
        if (event.results[i].isFinal) fin += `${text} `; else inter += text;
      }
      t.final = fin;
      t.interim = inter;
      const heard = `${fin}${inter}`.trim();
      if (!heard) return;
      t.heard = true;
      if (t.opts.onInterim) t.opts.onInterim(heard);
      if (t.opts.onLevel) t.opts.onLevel(0.6 + Math.random() * 0.4);
      clearTimeout(t.quiet);
      if (!t.opts.hold) t.quiet = setTimeout(() => softStop(t), TURN_REC_QUIET_MS);
    };
    r.onerror = (event) => { t.error = event.error; if (FATAL.includes(event.error)) endTurn(t); };
    r.onend = () => {
      if (t.done) return;
      if (!t.stopping && (t.opts.hold || !t.heard) && !FATAL.includes(t.error)) {
        try { r.start(); return; } catch (_) { /* fall through */ }
      }
      endTurn(t);
    };
    t.recognition = r;
    r.start();
  } catch (_) {
    t.error = "start";
    endTurn(t);
    return;
  }
  if (t.opts.onPhase) t.opts.onPhase("listening");
  later(t, TURN_MAX_MS, () => softStop(t));
  if (!t.opts.hold) later(t, TURN_NOTHING_MS, () => { if (!t.heard) softStop(t); });
}

async function recordTurn(t) {
  t.kind = "record";
  t.parts = [];
  try {
    t.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    endTurn(t, { error: micError(err) });
    return;
  }
  if (t.done) { stopTracks(t); return; }
  try {
    const type = pickType();
    t.recorder = type ? new MediaRecorder(t.stream, { mimeType: type }) : new MediaRecorder(t.stream);
    t.recorder.ondataavailable = (event) => { if (event.data && event.data.size) t.parts.push(event.data); };
    t.recorder.onstop = () => endTurn(t);
    t.recorder.start(250);
  } catch (_) {
    endTurn(t, { error: VOICE_ERRORS.start });
    return;
  }
  t.started = Date.now();
  if (t.opts.onPhase) t.opts.onPhase("listening");
  if (t.opts.onInterim) t.opts.onInterim("");
  watchSilence(t);
  later(t, TURN_MAX_MS, () => softStop(t));
}

/** Noise floor from the first 300 ms; stop after 1.2 s of quiet once speech started. */
function watchSilence(t) {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) {
    if (!t.opts.hold) later(t, 6000, () => softStop(t));   // no WebAudio: a fixed 6 s answer
    return;
  }
  try {
    const ctx = new Ctx();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(t.stream).connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    t.ctx = ctx;
    const start = performance.now();
    let floorSum = 0;
    let floorN = 0;
    let threshold = 0.02;
    let lastLoud = 0;
    const tick = () => {
      if (t.done || turn !== t) return;
      analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (let i = 0; i < data.length; i += 1) sum += data[i] * data[i];
      const rms = Math.sqrt(sum / data.length);
      const now = performance.now();
      if (now - start < NOISE_MS) {
        floorSum += rms;
        floorN += 1;
      } else {
        if (floorN) { threshold = Math.max(0.012, (floorSum / floorN) * 2.5); floorN = 0; }
        if (rms > threshold) {
          if (!t.heard && t.opts.onInterim) t.opts.onInterim("Listening…");
          t.heard = true;
          lastLoud = now;
        }
        if (!t.opts.hold && t.heard && now - lastLoud > TURN_QUIET_MS) { softStop(t); return; }
        if (!t.opts.hold && !t.heard && now - start > TURN_NOTHING_MS) { softStop(t); return; }
      }
      if (t.opts.onLevel) t.opts.onLevel(Math.min(1, rms / Math.max(threshold * 4, 0.05)));
      t.raf = requestAnimationFrame(tick);
    };
    tick();
  } catch (_) {
    if (!t.opts.hold) later(t, 6000, () => softStop(t));
  }
}

function endTurn(t, { silent = false, error = null } = {}) {
  if (t.done) return;
  t.done = true;
  t.timers.forEach(clearTimeout);
  clearTimeout(t.quiet);
  if (turn === t) turn = null;
  if (t.kind === "rec" && t.recognition) {
    const r = t.recognition;
    r.onresult = null; r.onerror = null; r.onend = null;
    try { r.abort(); } catch (_) { /* stopped */ }
  }
  if (t.kind === "record") {
    cancelAnimationFrame(t.raf);
    if (t.ctx) { try { t.ctx.close(); } catch (_) { /* closed */ } }
    if (t.recorder) {
      t.recorder.ondataavailable = null; t.recorder.onstop = null;
      try { if (t.recorder.state !== "inactive") t.recorder.stop(); } catch (_) { /* stopped */ }
    }
    stopTracks(t);
  }
  if (t.opts.onLevel) t.opts.onLevel(0);
  if (silent) return;
  const fail = (message) => { if (t.opts.onError) t.opts.onError(message); };
  if (error) { fail(error); return; }
  if (t.kind === "rec") {
    const text = `${t.final || ""} ${t.interim || ""}`.replace(/\s+/g, " ").trim();
    if (!text) { fail(VOICE_ERRORS[t.error] || VOICE_ERRORS.empty); return; }
    t.opts.onText(text, text);
    return;
  }
  const type = (t.recorder && t.recorder.mimeType) || "audio/webm";
  const blob = new Blob(t.parts || [], { type });
  if ((!t.heard && !t.opts.hold) || !t.started || Date.now() - t.started < MIN_NOTE_MS || blob.size < 800) { fail(VOICE_ERRORS.empty); return; }
  if (t.opts.onPhase) t.opts.onPhase("sending");
  transcribe(blob, `talk.${extFor(type)}`).then((res) => {
    if (!res.ok) { fail(res.error); return; }
    if (!res.text && !res.original) { fail(VOICE_ERRORS.empty); return; }
    t.opts.onText(res.text || res.original, res.original || res.text, res.code);
  });
}

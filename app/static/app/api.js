// fetch wrapper + the app's shared state (health, the broker, small caches).

import { actionKey, hold } from "./lib/busy.js";

const REQUEST_TIMEOUT_MS = 20000;

/** Shared state. Pages read it; main.js keeps `me` fresh. */
export const app = {
  health: window.CHEETI_HEALTH || { demo_mode: true, stt: "browser" },
  me: null,               // GET /api/me (via_default = not logged in, acting as Ravi Realty (demo))
  results: new Map(),     // listing id -> fresh RESULT (keeps timings + own recording for the detail page)
  ask: null,              // a requirement RESULT handed to #/ask (from Home samples or the inbox)
  inbox: null,            // last INBOX RESULT
  samples: null,          // GET /api/samples
  network: null,          // GET /api/network/summary {opportunities, incoming_requests, active}
  billing: null,          // GET /api/billing/me {plan, usage, invoices, sandbox}
};

export function friendly(message) {
  if (typeof message === "string" && message && message.length < 160) return message;
  return "Something went wrong. Please try again.";
}

/** fetch JSON with a timeout; never throws. Returns {ok, status, data, error}.
 *  `form` sends FormData (uploads) instead of a JSON body.
 *  Writes carry an Idempotency-Key (one per tap: a double tap or a retry gets the first answer)
 *  and keep the tapped button busy until the answer is in (F14). */
export async function api(path, { method = "GET", body, form, timeout = REQUEST_TIMEOUT_MS } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  const write = method !== "GET" && method !== "HEAD";
  const action = write ? actionKey(path) : null;
  const release = action ? hold(action.btn) : () => {};
  try {
    const opts = { method, headers: {}, signal: controller.signal, credentials: "same-origin" };
    if (action) opts.headers["Idempotency-Key"] = action.key;
    if (form) {
      opts.body = form;
    } else if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    let data = null;
    try { data = await res.json(); } catch (_) { data = null; }
    if (res.status === 402 && data && data.error === "plan limit") {
      document.dispatchEvent(new CustomEvent("cheeti:limit", { detail: data }));   // -> upgrade sheet
      const said = data.say && (data.say.en || "");
      return { ok: false, status: 402, error: friendly(said || "Plan limit reached"), data };
    }
    if (res.status === 423 && data && data.error === "network paused") {   // SafeSplit: an overdue settlement
      return { ok: false, status: 423, error: friendly(data.say && data.say.en), data };
    }
    if (!res.ok) return { ok: false, status: res.status, error: friendly(data && data.error), data };
    return { ok: true, status: res.status, data };
  } catch (err) {
    if (err && err.name === "AbortError") {
      return { ok: false, status: 0, error: "Cheeti took too long to answer. Please try again." };
    }
    return { ok: false, status: 0, error: "Can't reach Cheeti right now. Check your connection and retry." };
  } finally {
    clearTimeout(timer);
    release();
  }
}

export const live = () => Boolean(app.health && app.health.stt === "sarvam");

/** Reload the broker; tells the shell to redraw. */
/** Sample buttons depend on the broker's city (F12): drop them when broker or city changes. */
export function forgetSamples(me) {
  if (!app.me || !me || app.me.id !== me.id || app.me.city !== me.city) app.samples = null;
}

export async function loadMe() {
  const res = await api("/api/me");
  if (res.ok) {
    forgetSamples(res.data);
    app.me = res.data;
    document.dispatchEvent(new CustomEvent("cheeti:me", { detail: res.data }));
  }
  return res;
}

/** Refresh the network badge counts; tells the shell (and Home) when they change. */
export async function loadNetwork() {
  const res = await api("/api/network/summary");
  if (!res.ok) return res;
  const before = JSON.stringify(app.network);
  app.network = res.data;
  if (JSON.stringify(res.data) !== before) {
    document.dispatchEvent(new CustomEvent("cheeti:network", { detail: res.data }));
  }
  return res;
}

/** My plan + this month's usage (Home chip, Plans page). */
export async function loadBilling() {
  const res = await api("/api/billing/me");
  if (res.ok) app.billing = res.data;
  return res;
}

/** The broker's language as a say-key: te / hi / en. */
const SAY_KEY = "cheeti.say";   // English / Telugu / Hindi picked on a SafeSplit screen
const PICKED_KEY = "cheeti.lang";  // the language picked on the welcome screen

function stored(key) {
  try { return localStorage.getItem(key); } catch (_) { return null; }
}

/** en | te | hi | kn: the switch on SafeSplit screens, else (demo brokers) the welcome pick, else the profile. */
export function sayLang(me = app.me) {
  const picked = stored(SAY_KEY);
  if (["en", "te", "hi", "kn"].includes(picked)) return picked;
  const lang = (me && me.is_demo !== false && stored(PICKED_KEY)) || (me && me.language) || stored(PICKED_KEY) || "te-en";
  if (lang.startsWith("kn")) return "kn";
  return lang.startsWith("hi") ? "hi" : (lang === "en" ? "en" : "te");
}

export function setSayLang(lang) {
  try { if (lang) localStorage.setItem(SAY_KEY, lang); else localStorage.removeItem(SAY_KEY); } catch (_) { /* private mode */ }
}

export async function loadSamples() {
  if (app.samples) return app.samples;
  const res = await api("/api/samples?all=1");
  app.samples = res.ok ? res.data : [];
  return app.samples;
}

/** Broker name without the "(demo)" label, for greetings. */
export function shortName(me = app.me) {
  return String((me && me.name) || "Broker").replace(/\s*\((demo|sample)\)/i, "").trim();
}

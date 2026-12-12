// Hash router: #/home, #/listings, #/listings/L01 ... One page module per screen.
// A page module exports default { title, render(ctx) } and may return a cleanup function.

import { closeSheet, $ } from "./ui.js";
import { stopAll, stopSpeaking } from "./voice.js";

/** [pattern, tab, loader]. ":id" matches one path part. Order matters. */
const ROUTES = [
  ["welcome", null, () => import("./pages/welcome.js")],
  ["login", null, () => import("./pages/login.js")],
  ["home", "home", () => import("./pages/home.js")],
  ["listings", "listings", () => import("./pages/listings.js")],
  ["listings/:id", "listings", () => import("./pages/listing.js")],
  ["clients", "clients", () => import("./pages/clients.js")],
  ["clients/:id", "clients", () => import("./pages/client.js")],
  ["deals", "deals", () => import("./pages/deals.js")],
  ["ask", "home", () => import("./pages/ask.js")],
  ["inbox", "home", () => import("./pages/inbox.js")],
  ["update", "home", () => import("./pages/update.js")],
  ["talk", "home", () => import("./pages/talk.js")],
  ["more", "more", () => import("./pages/more.js")],
  ["settings", "more", () => import("./pages/settings.js")],
  ["privacy", "more", () => import("./pages/privacy.js")],
  ["voicelab", "more", () => import("./pages/voicelab.js")],
  ["network", "more", () => import("./pages/network.js")],
  ["network/deal/:id", "more", () => import("./pages/codeal.js")],
  ["trust", "more", () => import("./pages/trust.js")],
  ["plans", "more", () => import("./pages/plans.js")],
  ["pay/:id", "more", () => import("./pages/pay.js")],
  ["team", "more", () => import("./pages/team.js")],
  ["stats", "more", () => import("./pages/stats.js")],
];
export const DEFAULT = "#/home";

let nav = 0;            // bumps on every page change; late async work checks ctx.alive()
let cleanup = null;
let first = true;
let onChange = () => {};

/** Split "#/listings/L01" into {name, params, tab, loader, path}. null if unknown. */
export function match(hash) {
  const path = String(hash || "").replace(/^#\/?/, "").replace(/\/+$/, "").split("?")[0];
  const parts = path.split("/").filter(Boolean);
  for (const [pattern, tab, loader] of ROUTES) {
    const want = pattern.split("/");
    if (want.length !== parts.length) continue;
    const params = {};
    const ok = want.every((p, i) => {
      if (p.startsWith(":")) { params[p.slice(1)] = decodeURIComponent(parts[i]); return true; }
      return p === parts[i];
    });
    if (ok) return { name: want[0], pattern, params, tab, loader, path };
  }
  return null;
}

export function go(hash) {
  if (location.hash === hash) render(); else location.hash = hash;
}

/** Start routing; `changed(route, page)` lets the shell follow along. */
export function start(changed) {
  onChange = changed || onChange;
  window.addEventListener("hashchange", render);
  render();
}

async function render() {
  const route = match(location.hash);
  if (!route) { history.replaceState(null, "", DEFAULT); render(); return; }
  const id = ++nav;
  stopAll();
  stopSpeaking();
  closeSheet();
  if (cleanup) { try { cleanup(); } catch (_) { /* page already gone */ } cleanup = null; }
  const view = $("#view");
  let mod;
  try {
    mod = await route.loader();
  } catch (_) {
    if (id !== nav) return;
    view.innerHTML = `<div class="page"><div class="guide" role="alert"><p class="eyebrow">Couldn't open this page</p>
      <p class="guide-say">Check your connection and try again.</p>
      <button type="button" class="btn-solid mt-5" onclick="location.reload()">Retry</button></div></div>`;
    return;
  }
  if (id !== nav) return;
  const page = mod.default;
  const root = document.createElement("div");
  root.className = "page page-in";
  view.replaceChildren(root);
  const ctx = { root, params: route.params, route, alive: () => id === nav, go };
  onChange(route, page);
  document.title = `${typeof page.title === "function" ? page.title(route) : page.title} · Cheeti`;
  if (!first) window.scrollTo(0, 0);
  try {
    const out = await page.render(ctx);
    if (id === nav && typeof out === "function") cleanup = out;
  } catch (err) {
    if (id !== nav) return;
    root.innerHTML = `<div class="guide" role="alert"><p class="eyebrow">Something went wrong</p>
      <p class="guide-say">This screen hit a snag.</p>
      <a href="#/home" class="btn-solid mt-5">Back to Home</a></div>`;
  }
  if (id === nav && !first) {
    const title = root.querySelector("[data-page-title]");
    if (title) title.focus({ preventScroll: true });
  }
  first = false;
}

// Hash router: #/home, #/listings, #/listings/L01 ... One page module per screen.
// A page module exports default { title, render(ctx) } and may return a cleanup function.
// F13: pages swap with the View Transitions API (none under reduced motion), and from 1200 px
// Listings, Clients and Network show list | detail: the list page stays in a left pane while
// the detail pages change on the right.

import { closeSheet, emptyState, esc, reducedMotion, $ } from "./ui.js";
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
  ["long", "home", () => import("./pages/long.js")],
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

/** list | detail groups (desktop): the list route and the detail routes that sit beside it. */
const GROUPS = {
  listings: { details: ["listings/:id"], say: "Pick a listing to see it here", sub: "Its fields, the clients who fit and the send buttons open on this side.", art: "listings", href: "#/home", label: "Speak a new listing" },
  clients: { details: ["clients/:id"], say: "Pick a client to see the flats that fit", sub: "Matches, deals and their requirement open on this side.", art: "clients", href: "#/clients", label: "See all clients" },
  network: { details: ["network/deal/:id"], say: "Open a co-deal to see its SafeSplit", sub: "The agreement, the 5-step timeline and your money open on this side.", art: "network", href: "#/network", label: "Back to the network" },
};
const SPLIT = window.matchMedia("(min-width: 1200px)");
let master = null;      // {group, gen, root, cleanup}
let masterGen = 0;

function groupOf(route) {
  if (!SPLIT.matches || !route) return null;
  for (const [name, g] of Object.entries(GROUPS)) {
    if (route.pattern === name || g.details.includes(route.pattern)) return name;
  }
  return null;
}

function dropMaster() {
  if (!master) return;
  if (master.cleanup) { try { master.cleanup(); } catch (_) { /* gone */ } }
  master = null;
}

/** Draw (or refresh) the list page in the left pane. */
async function drawMaster(group, view) {
  const gen = ++masterGen;
  if (master && master.cleanup) { try { master.cleanup(); } catch (_) { /* gone */ } }
  const route = match(`#/${group}`);
  const pane = $(".split-master", view);
  const root = document.createElement("div");
  root.className = "page";
  if (match(location.hash) && match(location.hash).pattern === group) root.dataset.current = "1";   // the tour waits for it
  pane.replaceChildren(root);
  master = { group, gen, root, cleanup: null };
  let mod;
  try { mod = await route.loader(); } catch (_) { root.innerHTML = ""; return; }
  if (!master || master.gen !== gen) return;
  try {
    const out = await mod.default.render({ root, params: {}, route, alive: () => Boolean(master && master.gen === gen), go });
    if (master && master.gen === gen && typeof out === "function") master.cleanup = out;
  } catch (_) { /* the detail side still works */ }
  markCurrent();
}

/** Highlight the open item in the left pane. */
function markCurrent() {
  if (!master) return;
  const here = location.hash.split("?")[0];
  master.root.querySelectorAll("a[aria-current]").forEach((a) => a.removeAttribute("aria-current"));
  master.root.querySelectorAll(`a[href="${CSS.escape(here)}"]`).forEach((a) => a.setAttribute("aria-current", "page"));
}

/** Where the page goes: #view, or the right pane of the list | detail layout. */
function hostFor(route, view) {
  const group = groupOf(route);
  if (master && master.group !== group) { dropMaster(); view.replaceChildren(); }
  if (!group) return { host: view, group: null, fresh: false };
  let fresh = false;
  if (!master || !$(".split-view", view)) {
    view.innerHTML = `<div class="split-view"><section class="split-master" aria-label="${esc(group)} list"></section><div class="split-detail"></div></div>`;
    fresh = true;
  }
  if (fresh || route.pattern === group) drawMaster(group, view);
  else { master.root.removeAttribute("data-current"); markCurrent(); }
  return { host: $(".split-detail", view), group, fresh };
}

/** The right pane when only the list is open. */
const placeholder = (group) => ({
  title: { listings: "Listings", clients: "Clients", network: "Network" }[group],
  back: group === "network" ? "#/more" : undefined,
  render({ root }) {
    const g = GROUPS[group];
    root.innerHTML = `<div class="split-empty">${emptyState({ say: esc(g.say), sub: g.sub, art: g.art, href: g.href, label: g.label })}</div>`;
  },
});

const canTransition = () => Boolean(document.startViewTransition) && !reducedMotion() && !first;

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
  const resplit = () => { dropMaster(); render(); };
  if (SPLIT.addEventListener) SPLIT.addEventListener("change", resplit);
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
    dropMaster();
    view.innerHTML = `<div class="page"><div class="guide" role="alert"><p class="eyebrow">Couldn't open this page</p>
      <p class="guide-say">Check your connection and try again.</p>
      <button type="button" class="btn-solid mt-5" onclick="location.reload()">Retry</button></div></div>`;
    return;
  }
  if (id !== nav) return;
  const animate = canTransition();
  let target = null;
  let page = mod.default;
  const root = document.createElement("div");
  root.className = animate ? "page" : `page${first ? "" : " page-in"}`;
  root.dataset.current = "1";
  const ctx = { root, params: route.params, route, alive: () => id === nav, go };
  let out = null;
  const swap = () => {
    if (id !== nav) return;
    target = hostFor(route, view);
    if (target.group && route.pattern === target.group) {   // list only: the list is on the left, a hint on the right
      page = { ...placeholder(target.group), title: mod.default.title, back: mod.default.back };
      root.removeAttribute("data-current");
    }
    target.host.replaceChildren(root);
    onChange(route, page);
    document.title = `${typeof page.title === "function" ? page.title(route) : page.title} · Cheeti`;
    if (!first && !target.group) window.scrollTo(0, 0);
    out = page.render(ctx);
  };
  try {
    if (animate) {
      const vt = document.startViewTransition(swap);
      vt.ready.catch(() => {});      // a newer navigation skipped this one: not an error
      vt.finished.catch(() => {});
      await vt.updateCallbackDone;
    }
    else swap();
  } catch (_) {
    if (id !== nav) return;
    if (!out) swap();
  }
  try {
    const done = await out;
    if (id === nav && typeof done === "function") cleanup = done;
  } catch (err) {
    if (id !== nav) return;
    root.innerHTML = `<div class="guide" role="alert"><p class="eyebrow">Something went wrong</p>
      <p class="guide-say">This screen hit a snag.</p>
      <a href="#/home" class="btn-solid mt-5">Back to Home</a></div>`;
  }
  if (id === nav && !first) {
    const scope = target && target.group && route.pattern === target.group && master ? master.root : root;
    const title = scope.querySelector("[data-page-title]");
    if (title) title.focus({ preventScroll: true });
  }
  first = false;
}

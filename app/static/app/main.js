// Cheeti app entry: boot the broker, the frame and the hash router.

import { api, app, loadMe, loadNetwork } from "./api.js";
import { startLock } from "./components/lock.js";
import { upgradeSheet } from "./components/upgrade.js";
import { notificationsSheet } from "./components/safesplit.js";
import { buzz } from "./components/kit.js";
import { startTour } from "./components/tour.js";
import { drawShell, paintBadges } from "./components/shell.js";
import { startDock } from "./components/dock.js";
import { startLayout } from "./lib/layout.js";
import { startStudio } from "./lib/studio.js";
import { DEFAULT, match, start } from "./router.js";
import { storageGet, toast } from "./ui.js";

export const WELCOME_KEY = "cheeti.welcome.v1";
const NETWORK_POLL_MS = 15000;

/** Network badges: now, every 15 s while the app is visible, and when the broker changes. */
function pollNetwork() {
  loadNetwork();
  setInterval(() => { if (document.visibilityState === "visible") loadNetwork(); }, NETWORK_POLL_MS);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") loadNetwork(); });
}

/** /app/listings (a path deep link) -> /app#/listings, so the hash router takes over. */
function pathToHash() {
  const rest = location.pathname.replace(/^\/app\/?/, "").replace(/\/+$/, "");
  if (!location.hash && rest && match(`#/${rest}`)) {
    history.replaceState(null, "", `/app#/${rest}`);
  } else if (rest) {
    history.replaceState(null, "", `/app${location.hash || DEFAULT}`);
  }
}

/** First visit: the welcome cards once (then never again on this device). */
function firstHash() {
  const hash = location.hash;
  if (!storageGet(WELCOME_KEY) && (!hash || hash === "#/" || hash === DEFAULT)) return "#/welcome";
  return hash && match(hash) ? hash : DEFAULT;
}

/** "Send on WhatsApp" on a match: start (or move on) the deal for this client + listing. */
async function dealFromMatch(el) {
  const res = await api("/api/deals/from-match", { method: "POST",
    body: { listing_id: el.dataset.dealListing, client_id: el.dataset.dealClient } });
  if (!res.ok) return;
  if (res.data.created) toast("Deal started · see Deals", { href: "#/deals", label: "Deals" });
  document.dispatchEvent(new CustomEvent("cheeti:deals", { detail: res.data }));
}

/** Key taps get a 10 ms buzz on phones that support it (F13). */
const BUZZ = "[data-dock-mic], .btn-solid, .btn-ink, .btn-danger, .mic-btn, .talk-orb, .tab, .play-btn, .pinpad button, [data-upgrade]";

/** "/app#/home?tour=1" (the classic page's "Watch 60-sec demo"): drop the flag, start the judge tour. */
function tourFromLink() {
  if (!/[?&]tour=1\b/.test(location.hash)) return false;
  history.replaceState(null, "", `/app${location.hash.replace(/[?&]tour=1\b/, "")}`);
  return true;
}

function onClick(event) {
  if (event.target.closest(BUZZ)) buzz();
  const el = event.target.closest("[data-toast]");
  if (el) toast(el.dataset.toast);
  const deal = event.target.closest("[data-deal-listing][data-deal-client]");
  if (deal) dealFromMatch(deal);
  if (event.target.closest("[data-bell]")) notificationsSheet();   // SafeSplit news
}

async function boot() {
  pathToHash();
  const tour = tourFromLink();
  const want = tour ? (match(location.hash) ? location.hash : DEFAULT) : firstHash();   // the demo link skips the welcome cards
  if (location.hash !== want) history.replaceState(null, "", `/app${want}`);
  document.addEventListener("click", onClick);
  document.addEventListener("cheeti:me", () => { drawShell(); loadNetwork(); app.billing = null; });
  document.addEventListener("cheeti:network", () => paintBadges());
  document.addEventListener("cheeti:limit", (event) => upgradeSheet(event.detail));   // any 402 -> upgrade
  await loadMe();   // not logged in -> Ravi Realty (demo) with via_default; a judge is never blocked
  start(drawShell);
  startStudio();    // cursor, card light, mic pattern, tap pings (off under reduced motion)
  startDock();      // the Voice Dock: one mic, bottom centre, on every screen
  startLayout();    // desktop: fold the side console to a rail, resize / fold the list | detail split
  if (tour) setTimeout(startTour, 400);   // after the first page has drawn
  startLock();      // "Lock" in More + auto-lock after 5 minutes idle
  pollNetwork();    // badges: requests waiting (More), matches for my clients (Home)
}

boot();

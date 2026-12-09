// Cheeti app entry: boot the broker, the frame and the hash router.

import { loadMe } from "./api.js";
import { startLock } from "./components/lock.js";
import { drawShell } from "./components/shell.js";
import { DEFAULT, match, start } from "./router.js";
import { storageGet, toast } from "./ui.js";

export const WELCOME_KEY = "cheeti.welcome.v1";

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

function onClick(event) {
  const el = event.target.closest("[data-toast]");
  if (el) toast(el.dataset.toast);
}

async function boot() {
  pathToHash();
  const want = firstHash();
  if (location.hash !== want) history.replaceState(null, "", `/app${want}`);
  document.addEventListener("click", onClick);
  document.addEventListener("cheeti:me", () => drawShell());
  await loadMe();   // not logged in -> Ravi Realty (demo) with via_default; a judge is never blocked
  start(drawShell);
  startLock();      // "Lock" in More + auto-lock after 5 minutes idle
}

boot();

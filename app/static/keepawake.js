// Keep the server awake while a Cheeti page is open (finale fix 6).
// Render's free plan puts the app to sleep after ~15 minutes with no requests, and the first request after
// that waited ~12.5 s (measured 13 Dec). While this page is open it pings GET /api/health every 10 minutes,
// and once more when you come back to the tab after 10+ minutes away, so the next voice note never pays
// that wait. Nothing is sent but the ping itself; a failed ping is ignored.
(function () {
  "use strict";
  var EVERY_MS = 10 * 60 * 1000;
  var last = Date.now();
  function ping() {
    last = Date.now();
    try {
      fetch("/api/health", { method: "GET", cache: "no-store", credentials: "omit", keepalive: true }).catch(function () {});
    } catch (_) { /* old browser: nothing to do */ }
  }
  setInterval(ping, EVERY_MS);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible" && Date.now() - last >= EVERY_MS) ping();
  });
  window.cheetiKeepAwake = { every_ms: EVERY_MS, ping: ping };
})();

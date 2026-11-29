// Cheeti front end (vanilla JS, no build step).
"use strict";

const DEMO_BADGE =
  "Demo mode · browser voice + saved samples. Add a Sarvam key in .env for Telugu voice.";
const LIVE_BADGE = "Live · Sarvam voice";

/** Current health info from the server (null until loaded). */
let health = null;

/** GET a JSON endpoint; returns null on any failure. */
async function getJson(url) {
  try {
    const res = await fetch(url);
    if (!res.ok) return null;
    return await res.json();
  } catch (err) {
    console.warn("Request failed", url, err);
    return null;
  }
}

/** Update the header badge from /api/health. */
async function loadHealth() {
  health = await getJson("/api/health");
  const badge = document.getElementById("mode-badge");
  if (!badge || !health) return;
  badge.textContent = health.demo_mode ? DEMO_BADGE : LIVE_BADGE;
}

document.addEventListener("DOMContentLoaded", loadHealth);

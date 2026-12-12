// F13: light / dark / system. app.html paints the first frame; this changes it later (Settings).

const KEY = "cheeti.theme";
export const THEMES = [["system", "System", "device"], ["light", "Light", "sun"], ["dark", "Dark", "moon"]];

/** "system" | "light" | "dark" (what the broker picked). */
export function themePref() {
  try { return localStorage.getItem(KEY) || "system"; } catch (_) { return "system"; }
}

/** Remember the pick and repaint now; "system" follows prefers-color-scheme again. */
export function setTheme(pref) {
  const d = document.documentElement;
  try { localStorage.setItem(KEY, pref); } catch (_) { /* private mode: this visit only */ }
  d.dataset.themePref = pref;
  const dark = pref === "dark" || (pref === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  d.dataset.theme = dark ? "dark" : "light";
}

// Instant progress words for a slow voice / save request (finale fix 6).
// The first word shows on the tap. A later word shows only once the request has really been running
// that long, so the words never run ahead of the work. The times come from measured runs (13 Dec):
//   Sarvam speech-to-text 0.45–1.5 s · Gemini (fills empty fields) 0.6–1.2 s · our parser + matcher < 0.1 s
//   Render free plan waking from sleep: ~12.5 s for the first request.

const WAKING = "Still working… the server may be waking up";

export const STEPS = {
  // a recorded voice note: upload + Sarvam, then our reader + Gemini + matching
  note: [[0, "Reading your voice note…"], [1400, "Matching to your clients…"], [5000, WAKING]],
  // typed or browser-heard words (no Sarvam): reader + Gemini, then matching
  text: [[0, "Reading…"], [900, "Matching to your clients…"], [5000, WAKING]],
  // a client's requirement: reader, then the flats that fit
  client: [[0, "Reading the requirement…"], [900, "Finding flats that fit…"], [5000, WAKING]],
  // "L01 rented out", "rent 27 thousand": reader, then the change
  update: [[0, "Reading…"], [700, "Updating the listing…"], [5000, WAKING]],
};

/** Show the words of `kind` through `show(text)`; returns stop() (call it when the request ends). */
export function progress(show, kind = "text") {
  const steps = STEPS[kind] || STEPS.text;
  const timers = steps.slice(1).map(([ms, text]) => setTimeout(() => show(text), ms));
  show(steps[0][1]);
  return () => timers.forEach(clearTimeout);
}

/** A status line for a results area: <p class="progress-line">, updated in place. */
export function progressLine(text) {
  return `<p class="progress-line" role="status" aria-live="polite" data-progress>${text}</p>`;
}

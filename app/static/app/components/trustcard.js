// F18 Trust card: the OTHER broker's trust, shown before any reveal.
// Level + score (none for "New on Cheeti") + 3-4 reasons + "Why this score?". Never a name,
// a phone or a join date: the API sends none of them.

import { esc, icon } from "../ui.js";

const TONE = { Trusted: "tc-trusted", Good: "tc-good", Mixed: "tc-mixed", Careful: "tc-careful" };

function factorLine(f) {
  const sign = f.key !== "start" && f.points > 0 ? "+" : "";
  return `<li><span class="tc-pts font-num">${esc(sign)}${esc(f.points)}</span> ${esc(f.text)}</li>`;
}

/** The card as HTML (empty string when there is no card). */
export function trustCard(t, { title = "Their trust" } = {}) {
  if (!t) return "";
  const scored = t.score !== null && t.score !== undefined;
  const tone = t.is_new ? "tc-new" : (TONE[t.level] || "tc-good");
  const label = `${title}: ${t.level}${scored ? `, ${t.score} out of 100` : ""}`;
  const why = (t.factors || []).map(factorLine).join("");
  return `
    <section class="tc ${tone}" aria-label="${esc(label)}">
      <div class="tc-head">
        ${icon("shield", "w-4 h-4 flex-none")}
        <span class="tc-title">${esc(title)}</span>
        <span class="tc-level">${esc(t.level)}</span>
        ${scored ? `<span class="tc-score font-num">${esc(t.score)}<small>/100</small></span>` : ""}
      </div>
      <ul class="tc-reasons">${(t.reasons || []).map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
      ${why ? `<details class="tc-why"><summary>Why this score?</summary><ul>${why}</ul></details>` : ""}
      ${t.demo ? `<p class="tc-demo">Demo history (sample brokers)</p>` : ""}
    </section>`;
}

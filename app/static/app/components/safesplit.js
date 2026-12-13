// Cheeti SafeSplit (F09C) pieces shared by the co-deal page, Trust & payments, Home and the shell:
// money in paise, the trust chip, the 5-step timeline, the agreement sheet, "who took it?",
// the evidence pack, the bell, and one runner for every SafeSplit button.

import { api, loadNetwork, sayLang, setSayLang } from "../api.js";
import { askPin } from "./pin.js";
import { paise } from "../lib/format.js";
import { $, closeSheet, confirmSheet, copyText, esc, icon, sheet, toast } from "../ui.js";
import { statusPill } from "./kit.js";

/** 1348500 -> "₹13,485" (paise shown only when not whole). */
export { paise };

/** "18 Dec" from "2026-12-18T09:30". */
export function day(stamp) {
  if (!stamp) return "";
  const d = new Date(`${stamp.slice(0, 10)}T00:00:00`);
  return Number.isNaN(d.getTime()) ? stamp.slice(0, 10) : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

/** "in 2 days" / "today" / "tomorrow" until a stamp. */
export function until(stamp) {
  if (!stamp) return "";
  const ms = new Date(stamp).getTime() - Date.now();
  const days = Math.ceil(ms / 86400000);
  if (Number.isNaN(days)) return "";
  if (days <= 0) return "today";
  if (days === 1) return "tomorrow";
  return `in ${days} days`;
}

const BAND_TAG = { Trusted: "tag-green", New: "tag-paper", Low: "tag-amber" };

/** "Trusted · 4 settled" chip for a blind card (no name, no id). */
export function trustChip(x) {
  if (!x || !x.trust_band) return "";
  const n = Number(x.settled_count || 0);
  return `<span class="tag ${BAND_TAG[x.trust_band] || "tag-paper"} ss-chip" title="Trust from settled co-deals">${icon("shield", "w-3.5 h-3.5")} ${esc(x.trust_band)} · ${esc(n)} settled</span>`;
}

/** Due / Held / Released / Disputed / Overdue as one status pill (F13 kit). */
export function statusTag(s) {
  return statusPill(s.status, s.status_label || s.status);
}

/** The 5 steps: Agreed split ✓ -> Signed by both -> Deal closed -> Money in SafeSplit -> Released. */
export function timelineHTML(steps) {
  const next = steps.findIndex((s) => !s.done);
  const done = steps.filter((s) => s.done).length;
  const rail = steps.length > 1 ? Math.max(0, Math.min(1, (done - 1) / (steps.length - 1))) : 0;
  return `<ol class="ss-steps" style="--done:${rail.toFixed(3)}" aria-label="Co-deal progress: ${done} of ${steps.length} steps done">${steps.map((s, i) => `
    <li class="${s.done ? "is-done" : (i === next ? "is-next" : "")}">
      <span class="ss-dot" aria-hidden="true">${s.done ? icon("check", "w-3.5 h-3.5") : i + 1}</span>
      <span class="ss-step-label">${esc(s.label)}<span class="sr-only">${s.done ? " · done" : (i === next ? " · next" : "")}</span></span>
    </li>`).join("")}</ol>`;
}

// ------------------------------------------------------------------ language: English / Telugu / Hindi / Kannada

const SAY_LANGS = [["en", "English"], ["te", "Telugu"], ["hi", "Hindi"], ["kn", "Kannada"]];

/** The switch shown on SafeSplit sheets and pages. */
export function sayPicker() {
  const cur = sayLang();
  return `<div class="ss-lang" role="group" aria-label="Language">${SAY_LANGS.map(([k, label]) =>
    `<button type="button" data-say-pick="${k}" aria-pressed="${k === cur}">${label}</button>`).join("")}</div>`;
}

/** One text in all three languages; only the picked one shows (English when it's missing). */
export function sayText(map, render = (v) => esc(v)) {
  if (!map) return "";
  const cur = map[sayLang()] ? sayLang() : "en";
  return `<span data-say-group>${SAY_LANGS.filter(([k]) => map[k]).map(([k]) =>
    `<span data-say="${k}" ${k === cur ? "" : "hidden"}>${render(map[k])}</span>`).join("")}</span>`;
}

/** Make the switch inside `el` work (and remember the pick for every screen). */
export function bindSay(el) {
  el.addEventListener("click", (event) => {
    const b = event.target.closest("[data-say-pick]");
    if (!b) return;
    const lang = b.dataset.sayPick;
    setSayLang(lang);
    el.querySelectorAll("[data-say-pick]").forEach((n) => n.setAttribute("aria-pressed", String(n.dataset.sayPick === lang)));
    el.querySelectorAll("[data-say-group]").forEach((g) => {
      const has = g.querySelector(`[data-say="${lang}"]`) ? lang : "en";
      g.querySelectorAll("[data-say]").forEach((n) => { n.hidden = n.dataset.say !== has; });
    });
  });
}

// ------------------------------------------------------------------ agreement

/** The agreement sheet: 5 plain lines in my language, split, fees, the lock, the hash, Sign with PIN. */
export function agreementSheet(a) {
  return new Promise((resolve) => {
    let done = false;
    const texts = a.terms.text && Object.keys(a.terms.text).length ? a.terms.text : { en: a.lines || [] };
    const split = a.terms.split || {};
    const fees = a.terms.fees || {};
    const mine = a.side === "client" ? "client_broker_pct" : "listing_broker_pct";
    const theirs = a.side === "client" ? "listing_broker_pct" : "client_broker_pct";
    const signedLine = a.status === "signed"
      ? `Signed by both · Deal Lock till ${esc(day(a.lock_until))}`
      : (a.i_signed ? "You signed · waiting for your partner" : (a.they_signed ? "Your partner signed · your turn" : "Not signed yet"));
    const s = sheet({
      title: "Co-broking agreement",
      body: `
        <p class="eyebrow">${esc(a.id)} · ${esc(signedLine)}</p>
        ${sayPicker()}
        <div class="mt-2">${sayText(texts, (lines) => `<ol class="ss-lines">${lines.map((l) => `<li>${esc(l)}</li>`).join("")}</ol>`)}</div>
        <dl class="bill mt-3">
          <div><dt>Split</dt><dd class="font-num">You ${esc(split[mine])}% · ${esc(a.partner_name)} ${esc(split[theirs])}%</dd></div>
          <div><dt>Cheeti fee on your share</dt><dd class="font-num">${esc(fees[mine])}%</dd></div>
          <div><dt>Deal Lock</dt><dd>${esc(a.terms.protection_days)} days after both sign</dd></div>
          <div><dt>Hash</dt><dd><code class="ss-hash" title="${esc(a.terms_hash)}">${esc(a.hash_short)}…</code></dd></div>
        </dl>
        ${a.redacted ? '<p class="text-xs text-slate-600 mt-2">A party deleted their account: their name was removed. The hash is of the original terms.</p>' : ""}
        <div class="mt-4 grid gap-2">
          ${a.i_signed ? "" : `<button type="button" class="btn-ink w-full" data-sign autofocus>${icon("lock", "w-4 h-4")} Sign with PIN</button>`}
          <a href="${esc(a.print_url)}" target="_blank" rel="noopener" class="btn-outline w-full">Print / Save as PDF</a>
        </div>`,
      onClose: () => { if (!done) resolve(null); },
    });
    bindSay(s.el);
    const btn = $("[data-sign]", s.el);
    if (btn) {
      btn.addEventListener("click", async () => {
        done = true;
        s.close();
        const got = await askPin({ title: "Sign the agreement", text: "Your PIN confirms you agree (not a legal e-signature). When both brokers PIN-confirm, the 90-day Deal Lock starts.",
          url: `/api/trust/agreements/${encodeURIComponent(a.id)}/sign` });
        resolve(got);
      });
    }
  });
}

// ------------------------------------------------------------------ "who took it?"

/** The Deal Lock question. Resolves {closed_to, intro_id} or null. */
export function whoSheet(q) {
  return new Promise((resolve) => {
    let done = false;
    const s = sheet({
      title: "Who took it?",
      body: `
        ${sayPicker()}
        <p class="text-[15px] text-slate-700 mt-2">${sayText(q.say)}</p>
        <p class="text-xs text-slate-600 mt-1">You have a PIN-confirmed co-deal, so closing it in Cheeti asks this. Your partner is told either way.</p>
        <div class="grid gap-2 mt-4">${(q.options || []).map((o, i) => `
          <button type="button" class="${o.closed_to === "partner_client" ? "btn-ink" : "btn-outline"} w-full" data-who="${i}" ${i === 0 ? "autofocus" : ""}>${esc(o.label)}</button>`).join("")}</div>`,
      onClose: () => { if (!done) resolve(null); },
    });
    bindSay(s.el);
    s.el.addEventListener("click", (event) => {
      const b = event.target.closest("[data-who]");
      if (!b) return;
      done = true;
      const o = q.options[Number(b.dataset.who)];
      s.close();
      resolve({ closed_to: o.closed_to, intro_id: o.intro_id || null });
    });
  });
}

// ------------------------------------------------------------------ small input sheets

function inputSheet({ title, label, value = "", button, note = "", extra = "" }) {
  return new Promise((resolve) => {
    let done = false;
    const s = sheet({
      title,
      body: `<form class="grid gap-3" data-form>
          <label class="text-sm text-slate-700" for="ss-input">${esc(label)}</label>
          <input id="ss-input" type="text" ${/₹/.test(label) ? 'inputmode="numeric"' : ""} class="field ${/₹/.test(label) ? "font-num text-xl" : ""}" value="${esc(value)}" autofocus>
          ${extra}
          ${note ? `<p class="text-xs text-slate-600">${esc(note)}</p>` : ""}
          <button type="submit" class="btn-ink w-full">${esc(button)}</button>
        </form>`,
      onClose: () => { if (!done) resolve(null); },
    });
    const slider = $("input[type=range]", s.el);
    if (slider) slider.addEventListener("input", () => { const o = $("[data-out]", s.el); if (o) o.textContent = `${slider.value}%`; });
    $("[data-form]", s.el).addEventListener("submit", (event) => {
      event.preventDefault();
      done = true;
      const out = { value: $("#ss-input", s.el).value.trim() };
      const sel = $("select", s.el);
      if (sel) out.select = sel.value;
      const range = $("input[type=range]", s.el);
      if (range) out.range = Number(range.value);
      s.close();
      resolve(out);
    });
  });
}

const REASONS = [["wrong_amount", "Wrong amount"], ["not_paid", "I was not paid"], ["deal_not_closed", "The deal didn't close"], ["other", "Something else"]];

// ------------------------------------------------------------------ evidence pack

/** The evidence pack viewer: agreement + hash, offers, close event, payments, ledger (chain verified). */
export async function evidenceSheet(settlementId) {
  const res = await api(`/api/trust/settlements/${encodeURIComponent(settlementId)}/evidence`);
  if (!res.ok) { toast(res.error); return; }
  const e = res.data;
  const a = e.agreement || {};
  const row = (k, v) => `<div><dt>${esc(k)}</dt><dd>${v}</dd></div>`;
  sheet({
    title: `Evidence · ${settlementId}`,
    body: `
      <p class="ss-chain ${e.chain.ok ? "is-ok" : "is-bad"}" role="status">${e.chain.ok ? `${icon("check", "w-4 h-4")} Chain verified ✓ · ${esc(e.chain.rows)} records` : `Chain broken at record ${esc(e.chain.broken_at)}`}</p>
      <h3 class="section-title mt-4">Agreement</h3>
      <dl class="bill">
        ${row("Id", esc(a.id || "—"))}
        ${row("Hash", `<code class="ss-hash">${esc((a.terms_hash || "").slice(0, 16))}…</code> ${a.hash_ok ? "✓" : (a.redacted ? "(name removed)" : "✗")}`)}
        ${row("Signed (client's broker)", esc(a.client_signed_at || "—"))}
        ${row("Signed (listing's broker)", esc(a.listing_signed_at || "—"))}
      </dl>
      <h3 class="section-title mt-4">Split offers</h3>
      <ol class="ss-log">${(e.offers || []).map((o) => `<li><span class="font-num">${esc(o.at)}</span> ${esc(o.by)} ${esc(o.action)} · ${esc(o.split_client_pct)}% to the client's broker</li>`).join("") || "<li>None</li>"}</ol>
      <h3 class="section-title mt-4">Close event</h3>
      <p class="text-sm">${e.close_event ? `<span class="font-num">${esc(e.close_event.at)}</span> ${esc(e.close_event.event.replace("_", " "))} · ${esc((e.close_event.data || {}).closed_to || "")}` : "Not closed"}</p>
      <h3 class="section-title mt-4">Payments</h3>
      <ol class="ss-log">${(e.payments || []).map((p) => `<li><span class="font-num">${esc(p.at)}</span> ${esc(p.event.replace(/_/g, " "))}${p.data && p.data.amount_paise ? ` · ${esc(paise(p.data.amount_paise))}` : ""}</li>`).join("") || "<li>None yet</li>"}</ol>
      <h3 class="section-title mt-4">Ledger</h3>
      <ol class="ss-log">${(e.ledger || []).map((l) => `<li><span class="font-num">${esc(l.at)}</span> ${esc(l.event.replace(/_/g, " "))} <code class="ss-hash">${esc(l.hash.slice(0, 8))}</code></li>`).join("")}</ol>
      <button type="button" class="btn-outline w-full mt-4" data-sheet-close>Close</button>`,
  });
}

// ------------------------------------------------------------------ the bell

/** Notifications sheet (marks them read). */
export async function notificationsSheet() {
  const res = await api("/api/trust/me");
  if (!res.ok) { toast(res.error); return; }
  const list = res.data.notifications || [];
  const s = sheet({
    title: "Notifications",
    body: list.length
      ? `${sayPicker()}<ul class="ss-notes mt-2">${list.map((n) => `<li class="${n.read ? "" : "is-new"}"><a href="${esc(n.link || "#/trust")}" data-sheet-close>
          <span class="block">${sayText(n.text || {})}</span>
          <span class="text-xs text-slate-600 font-num">${esc(n.at.replace("T", " "))}</span></a></li>`).join("")}</ul>`
      : '<p class="text-[15px] text-slate-700">Nothing yet. Co-deal news (signatures, settlements, payments) shows up here.</p>',
  });
  bindSay(s.el);
  if (list.some((n) => !n.read)) {
    await api("/api/trust/notifications/read", { method: "POST" });
    loadNetwork();
  }
}

// ------------------------------------------------------------------ every SafeSplit button

/** Run one SafeSplit action. `c` = co-deal view (may be null), `s` = settlement view.
 *  Resolves true when something changed (the page reloads). */
export async function runAction(action, { c = null, s = null, go = null } = {}) {
  const sid = s && encodeURIComponent(s.id);
  const post = async (url, body, done) => {
    const res = await api(url, { method: "POST", body });
    if (!res.ok) { toast(res.error); return false; }
    if (done) toast(done);
    loadNetwork();
    return true;
  };
  const pin = async (title, text, url, done) => {
    const got = await askPin({ title, text, url });
    if (!got) return false;
    if (done) toast(done);
    loadNetwork();
    return true;
  };
  switch (action) {
    case "sign": {
      const got = await agreementSheet(c.agreement);
      if (got) { toast(got.status === "signed" ? "Signed by both · Deal Lock is on" : "Signed · waiting for your partner"); loadNetwork(); }
      return Boolean(got);
    }
    case "agreement": await agreementSheet(c.agreement); return false;
    case "amount": {
      const got = await inputSheet({ title: "Commission collected", label: "Total commission in ₹ (both shares)", value: String(Math.round(s.amount_total_paise / 100)),
        button: "Save amount", note: "Your partner sees it and can dispute it." });
      return got ? post(`/api/trust/settlements/${sid}/amount`, { amount_rupees: got.value }, "Amount saved · partner told") : false;
    }
    case "pay": {
      const res = await api(`/api/trust/settlements/${sid}/checkout`, { method: "POST" });
      if (!res.ok) { toast(res.error); return false; }
      if (go) go(res.data.pay_url); else location.hash = res.data.pay_url;
      return false;
    }
    case "share": {
      const url = `${location.origin}${s.share_path}`;
      const text = `Cheeti SafeSplit · commission payment link: ${url}`;
      if (navigator.share) { try { await navigator.share({ title: "Cheeti SafeSplit", text, url }); return false; } catch (_) { /* fall back to copy */ } }
      toast((await copyText(url)) ? "Pay link copied · it shows no names or numbers" : url);
      return false;
    }
    case "release": return pin("Confirm & release", "Both confirm -> money released now. Otherwise it releases 72 hours after payment, at the next check, if nobody disputes.",
      `/api/trust/settlements/${sid}/release`, "Release confirmed");
    case "refund": return pin("Refund SafeSplit money", "The flat was reopened. Both brokers confirm with PIN, then the money goes back.",
      `/api/trust/settlements/${sid}/cancel`, "Refund confirmed");
    case "direct": {
      const got = await inputSheet({ title: "I paid my partner directly", label: "Amount you paid in ₹", value: String(Math.round(s.partner_share_paise / 100)),
        button: "Record payment", note: "Cash or UPI outside Cheeti. Your partner confirms with their PIN, or disputes." });
      return got ? post(`/api/trust/settlements/${sid}/direct`, { amount_rupees: got.value }, "Recorded · waiting for your partner to confirm") : false;
    }
    case "confirm_direct": return pin("Confirm you got it", "Your PIN confirms your partner paid you. This settles the co-deal.",
      `/api/trust/settlements/${sid}/direct/confirm`, "Settled. Thank you!");
    case "deny": {
      const ok = await confirmSheet({ title: "Didn't get it?", text: "This opens a dispute: the settlement freezes and Cheeti builds the evidence pack.", yes: "I didn't get it", danger: true });
      return ok ? post(`/api/trust/settlements/${sid}/direct/deny`, {}, "Dispute opened") : false;
    }
    case "dispute": {
      const got = await inputSheet({ title: "Open a dispute", label: "What happened? (optional)", button: "Freeze & dispute",
        note: "The money stays frozen until you both agree on a fix.",
        extra: `<label class="text-sm text-slate-700" for="ss-reason">Reason</label><select id="ss-reason" class="field">${REASONS.map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select>` });
      return got ? post(`/api/trust/settlements/${sid}/dispute`, { reason: got.select, note: got.value }, "Dispute opened · money frozen") : false;
    }
    case "propose": {
      const p = s.proposal;  // pre-fill with their numbers when countering
      const split = p ? p.split_client_pct : ((s.breakdown && s.breakdown.split_client_pct) ?? 50);
      const mineIsClient = s.side === "client";
      const total = p ? p.total_paise : s.amount_total_paise;
      const got = await inputSheet({ title: p && p.by === "partner" ? "Propose another fix" : "Propose a fix", label: "Total commission in ₹", value: String(Math.round(total / 100)),
        button: "Send proposal", note: "Your partner agrees with their PIN, or proposes another.",
        extra: `<label class="text-sm text-slate-700" for="ss-split">Your share: <b data-out>${mineIsClient ? split : 100 - split}%</b></label>
          <input id="ss-split" type="range" class="net-range" min="0" max="100" step="5" value="${mineIsClient ? split : 100 - split}"
>` });
      if (!got) return false;
      const myShare = got.range;
      return post(`/api/trust/disputes/${encodeURIComponent(s.dispute.id)}/propose`,
        { amount_rupees: got.value, split_client_pct: mineIsClient ? myShare : 100 - myShare }, "Proposal sent");
    }
    case "agree": return pin("Agree to their fix", "Your PIN agrees. Paid money is released at once with the new split.",
      `/api/trust/disputes/${encodeURIComponent(s.dispute.id)}/agree`, "Agreed · dispute resolved");
    case "challenge": {
      const got = await inputSheet({ title: "Challenge this close", label: "Why do you think your client took it?", value: "", button: "Challenge",
        note: "Cheeti opens a dispute with the signed agreement as evidence." });
      return got ? post(`/api/trust/intros/${encodeURIComponent(c.intro_id)}/challenge`, { note: got.value }, "Challenge sent · dispute opened") : false;
    }
    case "evidence": await evidenceSheet(s.id); return false;
    default: closeSheet(); return false;
  }
}

/** For the Home card: "Money in SafeSplit: ₹13,020 releases in 2 days". */
export function homeLines(me) {
  const out = [];
  const held = (me.settlements || []).filter((s) => s.status === "held");
  const due = (me.settlements || []).filter((s) => ["due", "overdue"].includes(s.status) && s.i_collect);
  const owed = (me.settlements || []).filter((s) => ["due", "overdue", "awaiting_payment"].includes(s.status) && !s.i_collect);
  for (const s of held) out.push({ href: `#/network/deal/${s.intro_id}`, tone: "held", head: `Money in SafeSplit: ${s.my.net}`, sub: `${s.title} · releases ${until(s.release_after)}` });
  for (const s of due) out.push({ href: `#/network/deal/${s.intro_id}`, tone: s.status === "overdue" ? "late" : "due", head: `Settlement due: ${s.partner_share} to ${s.partner_name.replace(/\s*\((demo|sample)\)/i, "")}`, sub: `${s.title} · ${s.status === "overdue" ? "overdue · network paused" : `by ${day(s.due_at)}`}` });
  for (const s of owed) out.push({ href: `#/network/deal/${s.intro_id}`, tone: "due", head: `Partner owes you ${paise(s.my.share_paise)}`, sub: `${s.title} · ${s.status_label}` });
  for (const x of me.to_sign || []) out.push({ href: `#/network/deal/${x.intro_id}`, tone: "due", head: "Sign your co-broking agreement", sub: `Co-deal ${x.intro_id} · confirm with your PIN` });
  return out;
}

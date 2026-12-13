// #/settings: name, city, language -> PATCH /api/me (logged-in brokers only).

import { api, app, loadMe, setSayLang } from "../api.js";
import { $, confirmSheet, esc, icon, storageGet, storageSet, toast } from "../ui.js";
import { LANGS, LANG_KEY, cityOptions } from "./welcome.js";
import { THEMES, setTheme, themePref } from "../lib/theme.js";

export default {
  title: "Settings",
  back: "#/more",
  render({ root, go }) {
    const me = app.me || {};
    const guest = Boolean(me.via_default);
    root.innerHTML = `
      <div class="max-w-xl mx-auto">
        <h1 class="page-title" tabindex="-1" data-page-title><em>Settings</em></h1>
        ${guest ? `<div class="guide mt-4"><p class="eyebrow">Demo account</p>
            <p class="guide-say">Log in to change your name, city and language.</p>
            <a href="#/login" class="btn-solid mt-5">${icon("user", "w-4 h-4")} Log in</a></div>` : ""}
        <form class="card card-pad mt-4" data-settings ${guest ? 'aria-disabled="true"' : ""}>
          <fieldset ${guest ? "disabled" : ""} class="${guest ? "opacity-60" : ""}">
            <label class="label" for="st-name">Name or business</label>
            <input id="st-name" class="field" value="${esc(me.name || "")}" maxlength="60" autocomplete="organization">
            <label class="label mt-4" for="st-city">City</label>
            <select id="st-city" class="field">${cityOptions(me.city)}</select>
            <p class="mt-2 text-xs text-slate-600">Cheeti knows this city's areas.</p>
            <label class="label mt-4" for="st-lang">I speak</label>
            <select id="st-lang" class="field">
              ${LANGS.map(([code, name]) => `<option value="${code}" ${code === me.language ? "selected" : ""}>${esc(name)}</option>`).join("")}
            </select>
            <p class="mt-2 text-xs text-slate-600">Cheeti replies in the language you speak.</p>
            <p class="form-err" data-err role="alert" hidden></p>
            <button type="submit" class="btn-ink w-full mt-5">Save</button>
          </fieldset>
        </form>
        ${guest ? `<section class="card card-pad mt-4" aria-labelledby="lang-title">
          <h2 id="lang-title" class="card-title">Language <em>on this phone</em></h2>
          <label class="label mt-2" for="st-guest-lang">Cheeti replies in</label>
          <select id="st-guest-lang" class="field">
            ${LANGS.map(([code, name]) => `<option value="${code}" ${code === (storageGet(LANG_KEY) || "te-en") ? "selected" : ""}>${esc(name)}</option>`).join("")}
          </select>
        </section>` : ""}
        <section class="card card-pad mt-4" aria-labelledby="theme-title">
          <h2 id="theme-title" class="card-title">Appearance</h2>
          <p class="page-sub mt-1">Dark is easier on the eyes at night. System follows your phone.</p>
          <div class="seg theme-seg mt-4" role="radiogroup" aria-labelledby="theme-title" data-theme-pick>
            ${THEMES.map(([key, label, ico]) => `<button type="button" role="radio" aria-checked="${key === themePref()}" data-theme-opt="${key}">${icon(ico, "w-4 h-4")} ${esc(label)}</button>`).join("")}
          </div>
        </section>
        <section class="card card-pad mt-4" aria-labelledby="tf-title">
          <h2 id="tf-title" class="card-title">Network <em>trust filter</em></h2>
          <p class="page-sub mt-1">Only show intros from brokers with trust at or above this score. Brokers new on Cheeti still show.</p>
          <label class="label mt-3" for="st-trust">Only show intros from brokers with trust ≥</label>
          <select id="st-trust" class="field" ${guest ? "disabled" : ""}>
            <option value="">Off (show everyone)</option>
            <option value="55">55 · Mixed or better</option>
            <option value="70">70 · Good or better</option>
            <option value="85">85 · Trusted only</option>
          </select>
          ${guest ? `<p class="mt-2 text-xs text-slate-600">Log in to turn this on.</p>` : ""}
        </section>
        <section class="card card-pad mt-4" aria-labelledby="payout-title">
          <h2 id="payout-title" class="card-title">Payout account <em>(Razorpay test)</em></h2>
          <p class="page-sub mt-1">Your Razorpay Route linked account id. With Route on, SafeSplit sends your share there automatically.</p>
          <form data-payout class="mt-3">
            <label class="label" for="st-acc">Linked account id</label>
            <input id="st-acc" class="field font-num" placeholder="acc_XXXXXXXXXXXXXX" maxlength="18" autocomplete="off" spellcheck="false">
            <p class="form-err" data-payout-err role="alert" hidden></p>
            <button type="submit" class="btn-outline w-full mt-3">Save payout account</button>
          </form>
          <p class="text-xs text-slate-600 mt-3" data-route role="status">Checking payouts…</p>
        </section>
        <p class="mt-4 text-sm text-slate-600">${icon("lock", "w-3.5 h-3.5 inline -mt-0.5")} Phone: <span class="font-num">${esc(me.phone_masked || "not set")}</span> · shown masked, never shared.</p>
        ${guest ? "" : `<section class="card card-pad mt-4" aria-labelledby="devices-title">
          <h2 id="devices-title" class="card-title">Your <em>devices</em></h2>
          <p class="page-sub mt-1">Lost a phone, or logged in on a friend's? End every session, this one too.</p>
          <button type="button" class="btn-outline w-full mt-4" data-action="logout-all">${icon("logout", "w-4 h-4")} Log out all devices</button>
        </section>`}
      </div>`;

    const pickTheme = (key, focus = false) => {
      setTheme(key);
      root.querySelectorAll("[data-theme-opt]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.themeOpt === key)));
      if (focus) $(`[data-theme-opt="${key}"]`, root).focus();
    };
    $("[data-theme-pick]", root).addEventListener("click", (event) => {
      const b = event.target.closest("[data-theme-opt]");
      if (b) pickTheme(b.dataset.themeOpt);
    });
    $("[data-theme-pick]", root).addEventListener("keydown", (event) => {   // radio group: arrows move the pick
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
      event.preventDefault();
      const keys = THEMES.map((t) => t[0]);
      const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : -1;
      pickTheme(keys[(keys.indexOf(themePref()) + step + keys.length) % keys.length], true);
    });

    root.addEventListener("click", async (event) => {
      const el = event.target.closest('[data-action="logout-all"]');
      if (!el) return;
      const ok = await confirmSheet({ title: "Log out all devices?", text: "Every phone and computer logged in to this account is logged out, this one too. You log in again with your phone and PIN.", yes: "Log out all", danger: true });
      if (!ok) return;
      const res = await api("/api/auth/logout-all", { method: "POST" });
      if (!res.ok) { toast(res.error); return; }
      app.results.clear();
      await loadMe();
      toast("Logged out on all devices");
      go("#/login");
    });

    const guestLang = $("#st-guest-lang", root);
    if (guestLang) {
      guestLang.addEventListener("change", () => {
        storageSet(LANG_KEY, guestLang.value);
        setSayLang(null);
        toast("Language saved on this phone");
      });
    }

    const trustPick = $("#st-trust", root);   // F18: "only show intros from brokers with trust >= X"
    api("/api/trust/filter").then((res) => {
      if (res.ok && trustPick) trustPick.value = res.data.min_trust ? String(res.data.min_trust) : "";
    });
    trustPick.addEventListener("change", async () => {
      const res = await api("/api/trust/filter", { method: "PUT", body: { min_trust: trustPick.value ? Number(trustPick.value) : null } });
      if (!res.ok) { toast(res.error); return; }
      toast(res.data.min_trust ? `Showing brokers with trust ${res.data.min_trust}+` : "Trust filter off");
    });

    const routeLine = $("[data-route]", root);
    const showRoute = async () => {
      const res = await api("/api/payments/route-status");
      if (!res.ok) { routeLine.textContent = res.error; return; }
      const r = res.data;
      $("#st-acc", root).value = r.payout_account || "";
      routeLine.textContent = r.mode.sandbox ? "Payments: SANDBOX (no Razorpay keys). Payouts are recorded by Cheeti."
        : (r.active ? "Razorpay Route is on: shares go to linked accounts automatically (test mode)."
          : `${r.note || "Payouts are recorded by Cheeti."}${r.why ? ` (${r.why})` : ""}`);
    };
    $("[data-payout]", root).addEventListener("submit", async (event) => {
      event.preventDefault();
      const err = $("[data-payout-err]", root);
      const res = await api("/api/payments/payout-account", { method: "POST", body: { account_id: $("#st-acc", root).value.trim() } });
      if (!res.ok) { err.textContent = res.error; err.hidden = false; return; }
      err.hidden = true;
      toast(res.data.payout_account ? "Payout account saved" : "Payout account removed");
      showRoute();
    });
    showRoute();

    $("[data-settings]", root).addEventListener("submit", async (event) => {
      event.preventDefault();
      if (guest) return;
      const err = $("[data-err]", root);
      const body = { name: $("#st-name", root).value.trim(), city: $("#st-city", root).value.trim(), language: $("#st-lang", root).value };
      if (!body.name) { err.textContent = "Please add your name"; err.hidden = false; return; }
      err.hidden = true;
      const res = await api("/api/me", { method: "PATCH", body });
      if (!res.ok) { err.textContent = res.error; err.hidden = false; return; }
      storageSet(LANG_KEY, body.language);
      setSayLang(null);  // the profile language wins again
      await loadMe();
      toast("Saved");
    });
  },
};

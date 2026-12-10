// #/settings: name, city, language -> PATCH /api/me (logged-in brokers only).

import { api, app, loadMe } from "../api.js";
import { $, confirmSheet, esc, icon, storageSet, toast } from "../ui.js";
import { LANGS, LANG_KEY } from "./welcome.js";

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
            <input id="st-city" class="field" value="${esc(me.city || "")}" maxlength="40" autocomplete="address-level2">
            <label class="label mt-4" for="st-lang">I speak</label>
            <select id="st-lang" class="field">
              ${LANGS.map(([code, name]) => `<option value="${code}" ${code === me.language ? "selected" : ""}>${esc(name)}</option>`).join("")}
            </select>
            <p class="mt-2 text-xs text-slate-600">Cheeti replies in the language you speak.</p>
            <p class="form-err" data-err role="alert" hidden></p>
            <button type="submit" class="btn-ink w-full mt-5">Save</button>
          </fieldset>
        </form>
        <p class="mt-4 text-sm text-slate-600">${icon("lock", "w-3.5 h-3.5 inline -mt-0.5")} Phone: <span class="font-num">${esc(me.phone_masked || "not set")}</span> · shown masked, never shared.</p>
        ${guest ? "" : `<section class="card card-pad mt-4" aria-labelledby="devices-title">
          <h2 id="devices-title" class="card-title">Your <em>devices</em></h2>
          <p class="page-sub mt-1">Lost a phone, or logged in on a friend's? End every session, this one too.</p>
          <button type="button" class="btn-outline w-full mt-4" data-action="logout-all">${icon("logout", "w-4 h-4")} Log out all devices</button>
        </section>`}
      </div>`;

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
      await loadMe();
      toast("Saved");
    });
  },
};

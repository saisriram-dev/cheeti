// #/login: Log in / Sign up with phone + 4-digit PIN pad, and one-tap demo brokers.

import { api, app, forgetSamples, loadMe } from "../api.js";
import { MOBILE } from "../lib/format.js";
import { $, $$, colourFor, esc, initials, storageGet, toast } from "../ui.js";
import { LANG_KEY, cityOptions } from "./welcome.js";


function digits(text) {
  const d = String(text || "").replace(/\D/g, "");
  return d.length > 10 && d.startsWith("91") ? d.slice(-10) : d;
}

function demoCards(list) {
  if (!list.length) return '<p class="text-sm text-slate-600">Demo brokers are unavailable right now.</p>';
  return list.map((b) => `
    <button type="button" class="demo-card" data-demo="${esc(b.id)}" aria-label="Try as ${esc(b.name)}, one tap. Demo PIN ${esc(b.demo_pin)}">
      <span class="avatar" style="background:${colourFor(b.name)}" aria-hidden="true">${esc(initials(b.name))}</span>
      <span class="min-w-0">
        <span class="block font-display text-xl font-extrabold leading-tight tracking-tight">${esc(b.name)}</span>
        <span class="block text-xs text-slate-600">${esc(b.city)} · one tap, no typing</span>
        <span class="demo-pin">Demo PIN ${esc(b.demo_pin)}</span>
      </span>
    </button>`).join("");
}

export default {
  title: "Log in",
  async render({ root, go, alive }) {
    let mode = "login";
    let pin = "";
    let busy = false;
    root.innerHTML = `
      <div class="max-w-md mx-auto">
        <h1 class="page-title" tabindex="-1" data-page-title>Welcome <em>back</em></h1>
        <p class="page-sub">Your listings stay private to you. Log in with your phone and 4-digit PIN.</p>
        <div class="seg mt-5" role="tablist" aria-label="Log in or sign up">
          <button type="button" role="tab" data-mode="login" aria-selected="true">Log in</button>
          <button type="button" role="tab" data-mode="signup" aria-selected="false">Sign up</button>
        </div>
        <form class="card card-pad mt-4" data-form novalidate>
          <div data-signup hidden>
            <label class="label" for="su-name">Your name or business</label>
            <input id="su-name" class="field" autocomplete="organization" placeholder="e.g. Lakshmi Properties" maxlength="60">
            <label class="label mt-3" for="su-city">City</label>
            <select id="su-city" class="field">${cityOptions("Hyderabad")}</select>
          </div>
          <label class="label mt-3 first:mt-0" for="phone">Mobile number</label>
          <input id="phone" class="field font-num" type="tel" inputmode="numeric" autocomplete="tel-national" placeholder="98765 43210" maxlength="16">
          <p class="label mt-4" id="pin-label">4-digit PIN</p>
          <div class="pin-dots" data-dots role="img" aria-labelledby="pin-label" aria-describedby="pin-count" tabindex="0"><i></i><i></i><i></i><i></i></div>
          <p id="pin-count" class="sr-only" aria-live="polite">0 of 4 digits</p>
          <div class="pinpad" role="group" aria-label="PIN keypad">
            ${[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<button type="button" data-key="${n}" aria-label="${n}">${n}</button>`).join("")}
            <button type="button" class="k-fn" data-key="clear" aria-label="Clear PIN">Clear</button>
            <button type="button" data-key="0" aria-label="0">0</button>
            <button type="button" class="k-fn" data-key="back" aria-label="Delete last digit">⌫</button>
          </div>
          <p class="form-err" data-err role="alert" hidden></p>
          <button type="submit" class="btn-ink btn-lg w-full mt-4" data-submit>Log in</button>
        </form>
        <h2 class="section-title mt-8">Try as a demo broker</h2>
        <p class="page-sub">One tap. Sample listings and clients, labelled (sample).</p>
        <div class="demo-cards mt-3" data-demos><span class="sk h-24"></span><span class="sk h-24"></span></div>
        <a href="#/home" class="btn-link inline-flex items-center mt-4">Just look around first</a>
      </div>`;

    const dots = $$("[data-dots] i", root);
    const err = $("[data-err]", root);
    const phone = $("#phone", root);
    const showError = (message) => {
      err.textContent = message;
      err.hidden = !message;
      if (message) {
        const box = $("[data-dots]", root);
        box.classList.remove("shake");
        void box.offsetWidth;
        box.classList.add("shake");
      }
    };
    const drawPin = () => {
      dots.forEach((d, i) => d.classList.toggle("on", i < pin.length));
      $("#pin-count", root).textContent = `${pin.length} of 4 digits`;
    };
    const setMode = (next) => {
      mode = next;
      $$("[data-mode]", root).forEach((b) => b.setAttribute("aria-selected", String(b.dataset.mode === mode)));
      $("[data-signup]", root).hidden = mode !== "signup";
      $("[data-submit]", root).textContent = mode === "signup" ? "Create my account" : "Log in";
      $("[data-page-title]", root).innerHTML = mode === "signup" ? "Start <em>free</em>" : "Welcome <em>back</em>";
      showError("");
    };
    const done = async (res, hello) => {
      busy = false;
      if (!res.ok) {
        pin = "";
        drawPin();
        showError(res.error);
        return;
      }
      forgetSamples(res.data);
      app.me = res.data;
      await loadMe();
      toast(hello);
      go("#/home");
    };
    const submit = async () => {
      if (busy) return;
      const number = digits(phone.value);
      if (!MOBILE.test(number)) { showError("Enter a 10-digit mobile number (starts with 6-9)"); phone.focus(); return; }
      if (pin.length !== 4) { showError("Enter your 4-digit PIN"); return; }
      showError("");
      busy = true;
      if (mode === "signup") {
        const name = $("#su-name", root).value.trim();
        if (!name) { busy = false; showError("Please add your name or business name"); $("#su-name", root).focus(); return; }
        const body = { name, phone: number, pin, city: $("#su-city", root).value.trim() || "Hyderabad", language: storageGet(LANG_KEY) || "te-en" };
        await done(await api("/api/auth/signup", { method: "POST", body }), "Account created. Welcome to Cheeti!");
      } else {
        await done(await api("/api/auth/login", { method: "POST", body: { phone: number, pin } }), "Logged in");
      }
    };
    const press = (key) => {
      if (key === "back") pin = pin.slice(0, -1);
      else if (key === "clear") pin = "";
      else if (pin.length < 4) pin += key;
      drawPin();
      if (pin.length === 4 && mode === "login" && MOBILE.test(digits(phone.value))) submit();
    };

    root.addEventListener("click", (event) => {
      const tab = event.target.closest("[data-mode]");
      if (tab) { setMode(tab.dataset.mode); return; }
      const key = event.target.closest("[data-key]");
      if (key) { press(key.dataset.key); return; }
      const demo = event.target.closest("[data-demo]");
      if (demo && !busy) {
        busy = true;
        const name = $(".font-display", demo).textContent;
        api("/api/auth/demo", { method: "POST", body: { broker_id: demo.dataset.demo } })
          .then((res) => done(res, `You're in as ${name}`));
      }
    });
    root.addEventListener("submit", (event) => { event.preventDefault(); submit(); });
    // Keyboard: digits go to the PIN unless you're typing in a text box.
    const onKey = (event) => {
      if (event.target.matches && event.target.matches("input, textarea, select")) return;
      if (event.ctrlKey || event.metaKey || event.altKey || document.querySelector(".sheet-wrap")) return;
      if (/^\d$/.test(event.key)) { event.preventDefault(); press(event.key); }
      else if (event.key === "Backspace") { event.preventDefault(); press("back"); }
    };
    document.addEventListener("keydown", onKey);
    const cleanup = () => document.removeEventListener("keydown", onKey);
    $("[data-dots]", root).addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); submit(); }
    });
    phone.addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); $("[data-dots]", root).focus(); }
    });

    const res = await api("/api/demo/brokers");
    if (!alive()) { cleanup(); return undefined; }
    $("[data-demos]", root).innerHTML = demoCards(res.ok ? res.data : []);
    return cleanup;
  },
};

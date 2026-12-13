// #/welcome: three swipeable cards + language picker, shown once per device.

import { $, $$, esc, storageGet, storageSet } from "../ui.js";

export const LANG_KEY = "cheeti.lang";
const WELCOME_KEY = "cheeti.welcome.v1";
const SLIDES = [
  ["Speak it, it's listed", "Say a flat in Telugu-English, Hindi-English, Kannada-English or English. Cheeti writes the listing and finds the client."],
  ["Private by default", "Your listings are yours. Phone numbers stay locked and masked; nothing is shared unless you send it."],
  ["Close more deals", "The right client for every flat, a WhatsApp message ready to send, and a brief every morning."],
];
export const LANGS = [["te-en", "Telugu-English", "Tenglish"], ["hi-en", "Hindi-English", "Hinglish"], ["kn-en", "Kannada-English", "Bengaluru"], ["en", "English", "Only English"]];
export const CITIES = ["Hyderabad", "Bengaluru"];   // F12: the city decides which areas Cheeti knows

/** <option>s for the city picker; a city typed before F12 stays selectable. */
export function cityOptions(current) {
  const list = current && !CITIES.includes(current) ? [...CITIES, current] : CITIES;
  return list.map((c) => `<option value="${esc(c)}" ${c === (current || "Hyderabad") ? "selected" : ""}>${esc(c)}</option>`).join("");
}

export default {
  title: "Welcome",
  render({ root, go }) {
    const lang = storageGet(LANG_KEY) || "te-en";
    root.innerHTML = `
      <div class="welcome">
        <h1 class="sr-only" tabindex="-1" data-page-title>Welcome to Cheeti</h1>
        <div class="slides" data-slides tabindex="0" aria-label="About Cheeti, swipe for more" role="region">
          ${SLIDES.map(([title, text], i) => `
            <section class="slide" aria-label="${i + 1} of 3">
              <p class="slide-no" aria-hidden="true">0${i + 1}</p>
              <h2>${esc(title)}</h2>
              <p>${esc(text)}</p>
            </section>`).join("")}
        </div>
        <div class="dots" role="group" aria-label="Pick a card">
          ${SLIDES.map((_, i) => `<button type="button" data-dot="${i}" aria-label="Card ${i + 1}" aria-current="${i === 0}"></button>`).join("")}
        </div>
        <p class="eyebrow mt-4">I speak</p>
        <div class="lang-pick mt-2" role="radiogroup" aria-label="Your language">
          ${LANGS.map(([code, name, sub]) => `<button type="button" class="lang-opt" role="radio" data-lang="${code}" aria-checked="${code === lang}">${esc(name)}<small>${esc(sub)}</small></button>`).join("")}
        </div>
        <button type="button" class="btn-solid btn-lg w-full mt-5" data-action="start">Get started</button>
        <a href="#/home" class="btn-link w-full justify-center inline-flex items-center mt-1" data-action="skip">Skip for now</a>
      </div>`;
    const slides = $("[data-slides]", root);
    const dots = $$("[data-dot]", root);
    const sync = () => {
      const i = Math.round(slides.scrollLeft / Math.max(1, slides.clientWidth));
      dots.forEach((d, k) => d.setAttribute("aria-current", String(k === i)));
    };
    slides.addEventListener("scroll", () => requestAnimationFrame(sync), { passive: true });
    slides.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (step) { event.preventDefault(); slides.scrollBy({ left: step * slides.clientWidth, behavior: "smooth" }); }
    });
    root.addEventListener("click", (event) => {
      const dot = event.target.closest("[data-dot]");
      if (dot) { slides.scrollTo({ left: Number(dot.dataset.dot) * slides.clientWidth, behavior: "smooth" }); return; }
      const opt = event.target.closest("[data-lang]");
      if (opt) {
        $$("[data-lang]", root).forEach((b) => b.setAttribute("aria-checked", String(b === opt)));
        storageSet(LANG_KEY, opt.dataset.lang);
        return;
      }
      const action = event.target.closest("[data-action]");
      if (!action) return;
      storageSet(WELCOME_KEY, "1");
      if (action.dataset.action === "start") go("#/login");
    });
  },
};

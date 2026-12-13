// "Add client" sheet: speak or type a requirement -> read it -> Save as client.
// Also used by Ask (#/ask) to save the requirement on screen.

import { api, loadMe } from "../api.js";
import { MOBILE } from "../lib/format.js";
import { progress } from "../lib/progress.js";
import { $, display, esc, sheet, closeSheet, toast } from "../ui.js";
import { stopAll } from "../voice.js";
import { bindMiniMic, miniMicHTML } from "./mic.js";
import { headline } from "./result.js";
import { doublePrompt } from "./double.js";


function previewHTML(r) {
  const h = headline(r);
  const n = (r.matches || []).length;
  return `
    <div class="rounded-2xl bg-bone p-4">
      <p class="eyebrow">${esc(h.pill)}</p>
      <p class="font-display text-2xl font-extrabold tracking-tight leading-tight">${esc(h.title)}</p>
      <p class="font-semibold">${esc(h.big)} <span class="text-sm font-normal text-slate-600">${esc(h.small)}</span></p>
      <p class="mt-1 text-sm text-slate-600">${n ? `${n} flat${n === 1 ? "" : "s"} in your inventory fit` : "No flat fits yet — you'll see matches as you add listings"}</p>
    </div>`;
}

/** Save a requirement RESULT as a client. Resolves the saved client, or null. */
export async function saveClient(r, name, phone = "") {
  const body = { from_requirement: r.requirement, name: name || (r.requirement && r.requirement.name) || "New client" };
  if (phone) body.phone = phone;
  const res = await api("/api/clients", { method: "POST", body });
  if (!res.ok) { toast(res.error); return null; }
  loadMe();
  return res.data;
}

/** The second step: name + optional phone + Save. */
function saveStep(s, r, onSaved) {
  const slot = $("[data-step]", s.el);
  const suggested = display("name", r.requirement && r.requirement.name) || "";
  slot.innerHTML = `
    ${previewHTML(r)}
    <form data-save class="mt-4">
      <label class="label" for="ac-name">Client name</label>
      <input id="ac-name" class="field" value="${esc(suggested)}" placeholder="e.g. Priya" maxlength="60" required>
      <label class="label mt-3" for="ac-phone">Phone (optional · stored locked, shown masked)</label>
      <input id="ac-phone" class="field font-num" type="tel" inputmode="numeric" placeholder="98765 43210" maxlength="16">
      <p class="form-err" data-err role="alert" hidden></p>
      <button type="submit" class="btn-solid w-full mt-4">Save as client</button>
    </form>`;
  $("#ac-name", s.el).focus();
  $("[data-save]", s.el).addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = $("#ac-name", s.el).value.trim();
    const phone = $("#ac-phone", s.el).value.replace(/\D/g, "").slice(-10);
    const err = $("[data-err]", s.el);
    if (!name) { err.textContent = "Please add the client's name"; err.hidden = false; return; }
    if (phone && !MOBILE.test(phone)) { err.textContent = "Phone must be a 10-digit mobile number"; err.hidden = false; return; }
    const saved = await saveClient(r, name, phone);
    if (!saved) return;
    closeSheet();
    toast(`Saved ${saved.name}`);
    const double = saved.possible_duplicate;   // F14: "Looks like C03 — Merge / Keep both"
    if (double && await doublePrompt({ kind: "client", newId: saved.id, double }) === "merged") {
      onSaved({ id: double.client_id, name: saved.name });
      return;
    }
    onSaved(saved);
  });
}

/** Open the sheet. With `result` it skips straight to the Save step. */
export function openAddClient({ result = null, onSaved }) {
  const s = sheet({
    title: result ? "Save as client" : "Add a client",
    onClose: () => stopAll(),
    body: `<div data-step>
        <form data-read>
          <label for="ac-text" class="text-sm text-slate-700">Say or type what the client needs</label>
          <div class="input-row mt-2">
            <textarea id="ac-text" rows="3" class="field flex-1 min-w-0" autofocus placeholder="Client Priya, 2BHK in Kondapur or Gachibowli, budget 30k, car parking"></textarea>
            ${miniMicHTML("Speak the client's requirement")}
          </div>
          <p class="form-err" data-err role="alert" hidden></p>
          <button type="submit" class="btn-ink w-full mt-3">Read the requirement</button>
        </form>
      </div>`,
  });
  if (result) { saveStep(s, result, onSaved); return; }
  const input = $("#ac-text", s.el);
  const err = $("[data-err]", s.el);
  let busy = false;
  const read = async (text, source) => {
    if (busy) return;
    if (!text) { err.textContent = "Say or type the requirement first"; err.hidden = false; return; }
    busy = true;
    err.hidden = true;
    const btn = $('[data-read] button[type="submit"]', s.el);
    const stop = progress((words) => { btn.textContent = words; }, "client");
    const res = await api("/api/text", { method: "POST", body: { text, kind: "requirement", source } });
    stop();
    busy = false;
    if (!document.contains(s.el)) return;
    btn.textContent = "Read the requirement";
    if (!res.ok) { err.textContent = res.error; err.hidden = false; return; }
    saveStep(s, res.data, onSaved);
  };
  const mic = $('[data-action="mini-mic"]', s.el);
  mic.addEventListener("click", bindMiniMic(mic, input, {
    onText: (text) => read(text, "speech"),
    onError: (message) => { err.textContent = message; err.hidden = false; },
  }));
  $("[data-read]", s.el).addEventListener("submit", (event) => { event.preventDefault(); read(input.value.trim()); });
}

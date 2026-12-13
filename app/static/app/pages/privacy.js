// #/privacy: six promises (English + Telugu-English), what Cheeti holds, the access log,
// Export my data, and Delete everything (type DELETE + PIN).

import { api, app, loadMe } from "../api.js";
import { askPin } from "../components/pin.js";
import { blobUrl, deliverFile, exportName, tapStillFresh } from "../lib/download.js";
import { $, emptyState, errorState, esc, icon, plural, toast } from "../ui.js";

const PROMISES = [
  ["home", "Your listings are yours. We never sell or share them.", "Mee listings meeve. Memu evvariki ammamu, share cheyyamu."],
  ["lock", "Owner numbers are encrypted and hidden.", "Owner numbers lock chesi, daachi pedatham."],
  ["mic", "Voice notes become text, then the audio is deleted.", "Voice note text ga maarutundi, tarvata audio delete avutundi."],
  ["user", "Nothing leaves your phone without your tap.", "Meeru tap cheyyakunda emi bayataki vellavu."],
  ["network", "The Cheeti Network is blind and off by default.", "Cheeti Network blind, mamuluga off lo untundi."],
  ["reset", "Delete everything, anytime.", "Eppudaina, motham delete cheyyochu."],
];
const COUNTS = [["listings", "Listings", "listing"], ["clients", "Clients", "client"], ["deals", "Deals", "deal"], ["photos", "Photos", "photo"]];

/** 1733741520.5 -> "4:12 PM" today, else "8 Dec, 4:12 PM". */
export function when(seconds) {
  const d = new Date(seconds * 1000);
  const time = d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true }).toUpperCase();
  if (d.toDateString() === new Date().toDateString()) return time;
  return `${d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}, ${time}`;
}

function promisesHTML() {
  return `<ol class="pv-promises" aria-label="Our six promises">${PROMISES.map(([ico, en, te]) => `
    <li class="pv-promise"><span class="m-ico" aria-hidden="true">${icon(ico, "w-5 h-5")}</span>
      <span><span class="block font-semibold">${esc(en)}</span><span class="pv-promise-te" lang="te-Latn">${esc(te)}</span></span></li>`).join("")}</ol>`;
}

function countsHTML(counts) {
  return `<div class="count-tiles">${COUNTS.map(([key, label, word]) => `
    <div class="count-tile" aria-label="${esc(plural(counts[key] || 0, word))}"><b class="font-num">${counts[key] || 0}</b><span>${esc(label)}</span></div>`).join("")}</div>`;
}

function logHTML(log) {
  if (!log.length) {
    return emptyState({ eyebrow: "Nothing yet", say: "When you view a number, log in or export, it shows here.", href: "#/listings", label: "See my listings" });
  }
  return `<ul class="menu access-log">${log.map((item) => `
    <li class="log-row"><span>${esc(item.text)}</span><span class="log-time font-num">${esc(when(item.at))}</span></li>`).join("")}</ul>`;
}

const SKELETON = `<div class="stack mt-4" aria-busy="true" aria-label="Loading"><span class="sk h-24 w-full"></span><span class="sk h-40 w-full"></span></div>`;

export default {
  title: "Privacy",
  back: "#/more",
  async render({ root, alive, go }) {
    root.innerHTML = `
      <div class="max-w-2xl mx-auto stack">
        <div class="flex items-center gap-3">
          <span class="q-ico w-11 h-11 rounded-2xl bg-paper border border-slate-200 grid place-items-center flex-none">${icon("shield", "w-6 h-6")}</span>
          <h1 class="page-title" tabindex="-1" data-page-title>Private by <em>default</em></h1>
        </div>
        <p class="page-sub">You guard your inventory like gold. So do we.</p>
        ${promisesHTML()}
        <div data-live>${SKELETON}</div>
      </div>`;
    const live = $("[data-live]", root);

    const load = async () => {
      live.innerHTML = SKELETON;
      const res = await api("/api/privacy");
      if (!alive()) return;
      if (!res.ok) {
        live.innerHTML = errorState(res.error);
        return;
      }
      live.innerHTML = `
        <h2 class="section-title">What Cheeti holds for you</h2>
        ${countsHTML(res.data.counts)}
        <h2 class="section-title mt-6">Access log</h2>
        <p class="page-sub">The last 20 things done with your private data.</p>
        <div class="mt-2">${logHTML(res.data.log)}</div>
        <h2 class="section-title mt-6">Your data</h2>
        <nav class="menu" aria-label="Your data">
          <button type="button" class="menu-item" data-action="export"><span class="m-ico">${icon("note", "w-5 h-5")}</span><span class="min-w-0"><span class="block">Export my data</span><span class="m-sub">A JSON file with everything, numbers in full. Only you download it.</span></span><span class="chev">${icon("chev", "w-5 h-5")}</span></button>
          <button type="button" class="menu-item danger" data-action="delete"><span class="m-ico">${icon("reset", "w-5 h-5")}</span><span class="min-w-0"><span class="block">Delete everything</span><span class="m-sub">${app.me && app.me.is_demo ? "Demo account: your data goes back to the samples" : "Your listings, clients and this account. Can't be undone. Signed co-deal records stay for your partner, without your name."}</span></span><span class="chev">${icon("chev", "w-5 h-5")}</span></button>
        </nav>`;
    };

    let exporting = false;
    const exportData = async (btn) => {
      if (exporting) return;
      exporting = true;
      if (btn) btn.setAttribute("aria-busy", "true");
      toast("Preparing your file…", { ms: 1800 });
      const stop = new AbortController();
      const timer = setTimeout(() => stop.abort(), 30000);
      try {
        const res = await fetch("/api/me/export", { credentials: "same-origin", cache: "no-store", signal: stop.signal });
        if (!res.ok) throw new Error("export");
        const name = exportName();
        const blob = new Blob([await res.text()], { type: "application/json" });
        if (tapStillFresh()) {
          const how = await deliverFile(blob, name);
          if (how === "saved") toast(`Saved ${name} · see your Downloads`, { ok: true });
          else if (how === "shared") toast("Your file is shared", { ok: true });
          else if (how === "opened") toast("Your data opened in a new tab · use Save there", { ok: true });
          else if (how === "failed") toast("Your browser blocked the file", { href: blobUrl(blob), download: name, label: "Save file", ms: 15000 });
        } else {
          // The server took long enough that Chrome no longer counts the tap: one more tap saves it.
          toast("Your file is ready", { href: blobUrl(blob), download: name, label: "Save file", ms: 15000, ok: true });
        }
      } catch (_) {
        toast("Couldn't export right now. Please try again.");
      } finally {
        clearTimeout(timer);
        exporting = false;
        if (btn) btn.removeAttribute("aria-busy");
      }
      if (alive()) load();
    };

    const deleteAll = async () => {
      const demo = Boolean(app.me && app.me.is_demo);
      const got = await askPin({
        title: "Delete everything?",
        text: demo ? "This is a demo account: every listing and client goes back to the samples."
          : "All your listings, clients and your account are deleted for good. Export first if you want a copy. One exception: signed co-broking agreements, SafeSplit settlements and their records stay for the other broker as proof, with your name replaced by \"Deleted broker\"; the trust ledger keeps your broker id (like B07). Late payments and lost disputes stay linked to a one-way code of your phone number, so a new account on the same number starts with them.",
        before: `<label class="label mt-3" for="del-word">Type DELETE to confirm</label>
          <input id="del-word" class="field font-num" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="DELETE" autofocus>`,
        url: "/api/me/delete",
        extra: (pad) => {
          const word = ($("#del-word") || {}).value || "";
          if (word.trim() !== "DELETE") { pad.error("Type DELETE first"); return null; }
          return { confirm: "DELETE" };
        },
      });
      if (!got) return;
      app.results.clear();
      app.inbox = null;
      await loadMe();
      if (got.account_deleted) { toast("Everything is deleted. Goodbye for now."); go("#/login"); return; }
      toast("Demo data is back to the samples");
      if (alive()) load();
    };

    root.addEventListener("click", (event) => {
      const el = event.target.closest("[data-action]");
      if (!el) return;
      if (el.dataset.action === "retry") load();
      else if (el.dataset.action === "export") exportData(el);
      else if (el.dataset.action === "delete") deleteAll();
    });
    await load();
  },
};

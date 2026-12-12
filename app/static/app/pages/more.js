// #/more: Privacy, Network, Stats, Settings, Demo controls (Judge mode, tour, SafeSplit scene), Log out.

import { api, app, loadMe, shortName } from "../api.js";
import { lockNow } from "../components/lock.js";
import { startTour } from "../components/tour.js";
import { closeSheet, colourFor, confirmSheet, esc, icon, initials, sheet, toast } from "../ui.js";

function item({ href = "", action = "", ico, title, sub = "", danger = false }) {
  const inner = `<span class="m-ico">${icon(ico, "w-5 h-5")}</span><span class="min-w-0"><span class="block">${esc(title)}</span>${sub ? `<span class="m-sub">${esc(sub)}</span>` : ""}</span><span class="chev">${icon("chev", "w-5 h-5")}</span>`;
  const cls = `menu-item${danger ? " danger" : ""}`;
  return href
    ? `<a href="${esc(href)}" class="${cls}">${inner}</a>`
    : `<button type="button" class="${cls}" data-action="${esc(action)}">${inner}</button>`;
}

/** "2 requests waiting" when brokers asked for intros, else what the network is. */
function networkSub() {
  const n = app.network || {};
  if (n.counter_offers) return `${n.counter_offers} counter offer${n.counter_offers === 1 ? "" : "s"} to answer`;
  if (n.incoming_requests) return `${n.incoming_requests} request${n.incoming_requests === 1 ? "" : "s"} waiting for you`;
  if (n.opportunities) return `${n.opportunities} blind match${n.opportunities === 1 ? "" : "es"} for your clients`;
  return "Co-broke without showing your inventory";
}

/** SafeSplit: what needs me, else what it is. */
function trustSub() {
  const n = app.network || {};
  if (n.settlements_due) return `${n.settlements_due} settlement${n.settlements_due === 1 ? "" : "s"} to pay`;
  if (n.disputes_open) return `${n.disputes_open} open dispute${n.disputes_open === 1 ? "" : "s"}`;
  if (n.held_paise) return "Money held in SafeSplit";
  return "Trust score, settlements, evidence";
}

/** "Pro trial · 9 days left", "Free · upgrade any time", "Pro · ₹299 founding". */
function planSub() {
  const p = app.billing && app.billing.plan;
  if (!p) return "Free, Pro or Team · see what you use";
  if (p.trial && p.trial_days_left !== null) return `${p.label} · ${p.trial_days_left} days left`;
  if (p.plan === "free") return "Free · upgrade any time";
  return p.coupon === "FOUNDING299" && p.plan === "pro" ? `${p.label} · founding price` : p.label;
}

export default {
  title: "More",
  render({ root, go }) {
    const me = app.me || {};
    const guest = Boolean(me.via_default);
    root.innerHTML = `
      <div class="max-w-2xl mx-auto stack">
        <h1 class="page-title" tabindex="-1" data-page-title><em>More</em></h1>
        <section class="card card-pad flex items-center gap-4" aria-label="Your account">
          <span class="avatar w-14 h-14 rounded-full flex items-center justify-center font-bold flex-none" style="background:${colourFor(me.name || "?")}" aria-hidden="true">${esc(initials(me.name))}</span>
          <div class="min-w-0">
            <p class="font-display text-2xl font-extrabold tracking-tight leading-tight">${esc(me.name || "Broker")}</p>
            <p class="text-sm text-slate-600">${esc(me.city || "")}${me.phone_masked ? ` · <span class="font-num">${esc(me.phone_masked)}</span>` : ""}${guest ? " · not logged in" : ""}</p>
          </div>
        </section>
        <nav class="menu" aria-label="Account and tools">
          ${item({ href: "#/privacy", ico: "shield", title: "Privacy", sub: "Access log, export, delete everything" })}
          ${item({ href: "#/plans", ico: "rupee", title: "Plan & billing", sub: planSub() })}
          ${item({ href: "#/team", ico: "users", title: "Team", sub: "Team plan: up to 5 brokers, one dashboard" })}
          ${item({ href: "#/network", ico: "network", title: "Network", sub: networkSub() })}
          ${item({ href: "#/trust", ico: "shield", title: "Trust & payments", sub: trustSub() })}
          ${item({ href: "#/stats", ico: "stats", title: "Stats", sub: "Voice-to-card time, accuracy, SafeSplit proof" })}
          ${item({ href: "#/settings", ico: "gear", title: "Settings", sub: "Name, city, language" })}
          ${item({ action: "lock", ico: "lock", title: "Lock", sub: "PIN to open again · locks itself after 5 minutes idle" })}
        </nav>
        <h2 class="section-title" id="demo">Demo controls</h2>
        <nav class="menu" aria-label="Demo controls">
          ${me.is_demo ? item({ action: "judge", ico: "play", title: "Judge mode", sub: "One tap: fresh demo data, in as Ravi, the tour starts on Home" }) : ""}
          ${item({ action: "tour", ico: "compass", title: "Judge tour", sub: "7 stops: mic, Talk mode, Deals, Network, Privacy, Plan, SafeSplit" })}
          ${me.is_demo ? item({ action: "stage", ico: "shield", title: "Stage the SafeSplit scene", sub: "Ravi ↔ Sri Homes: Priya + Kondapur 2BHK, signed 50/50, Deal Lock on" }) : ""}
          ${me.is_demo ? item({ action: "reset", ico: "reset", title: "Reset demo data", sub: `Put ${shortName(me)}'s sample listings and clients back` }) : ""}
          ${item({ action: "switch", ico: "swap", title: "Switch demo broker", sub: "Ravi Realty (demo) or Sri Homes (demo)" })}
          ${item({ href: "#/voicelab", ico: "speaker", title: "Voice lab", sub: "Pick Cheeti's voice: speaker, pace, Telugu / Hindi / English samples" })}
        </nav>
        <nav class="menu" aria-label="Session">
          ${guest ? item({ href: "#/login", ico: "user", title: "Log in or sign up", sub: "Phone + 4-digit PIN" }) : item({ action: "logout", ico: "logout", title: "Log out", danger: true })}
          ${item({ href: "/", ico: "globe", title: "Open the classic page", sub: "The Round 2 workspace" })}
        </nav>
        <p class="text-center text-xs text-slate-600">Cheeti · ${app.health.demo_mode ? "Demo mode" : "Live · Sarvam"} · sample people are labelled (sample)</p>
      </div>`;

    const reset = async () => {
      const ok = await confirmSheet({ title: "Reset demo data?", text: `All of ${shortName(me)}'s listings and clients go back to the samples. Anything you added in this demo is deleted.`, yes: "Reset", danger: true });
      if (!ok) return;
      const res = await api("/api/demo/reset", { method: "POST" });
      if (!res.ok) { toast(res.error); return; }
      app.results.clear();
      app.inbox = null;
      await loadMe();
      toast("Demo data is back to the samples");
    };

    const switchBroker = async () => {
      const res = await api("/api/demo/brokers");
      const list = res.ok ? res.data : [];
      const s = sheet({
        title: "Switch demo broker",
        body: list.length ? `<div class="demo-cards">${list.map((b) => `
          <button type="button" class="demo-card" data-demo="${esc(b.id)}" ${b.id === me.id ? 'aria-current="true"' : ""}>
            <span class="avatar" style="background:${colourFor(b.name)}" aria-hidden="true">${esc(initials(b.name))}</span>
            <span class="min-w-0"><span class="block font-semibold">${esc(b.name)}</span><span class="demo-pin">Demo PIN ${esc(b.demo_pin)}</span>${b.id === me.id ? '<span class="block text-xs text-slate-600 mt-1">You are here</span>' : ""}</span>
          </button>`).join("")}</div>` : '<p class="text-sm">Demo brokers are unavailable right now.</p>',
      });
      s.el.addEventListener("click", async (event) => {
        const card = event.target.closest("[data-demo]");
        if (!card) return;
        const out = await api("/api/auth/demo", { method: "POST", body: { broker_id: card.dataset.demo } });
        if (!out.ok) { toast(out.error); return; }
        closeSheet();
        app.results.clear();
        app.inbox = null;
        await loadMe();
        toast(`You're in as ${out.data.name}`);
        go("#/home");
      });
    };

    /** Judge mode: both demo brokers back to samples, in as Ravi, Home + the tour. */
    const judge = async (el) => {
      if (el.disabled) return;
      el.disabled = true;
      el.setAttribute("aria-busy", "true");
      const res = await api("/api/demo/judge", { method: "POST" });
      el.disabled = false;
      el.removeAttribute("aria-busy");
      if (!res.ok) { toast(res.error); return; }
      app.results.clear();
      app.inbox = null;
      await loadMe();
      go("#/home");
      startTour();
      toast("Judge mode: fresh demo, in as Ravi Realty (demo)");
    };

    /** A signed co-deal Ravi <-> Sri Homes, then open its SafeSplit timeline. */
    const stage = async (el) => {
      if (el.disabled) return;
      el.disabled = true;
      el.setAttribute("aria-busy", "true");
      const res = await api("/api/demo/safesplit-scene", { method: "POST" });
      el.disabled = false;
      el.removeAttribute("aria-busy");
      if (!res.ok) { toast(res.error); return; }
      toast("Scene ready: signed 50/50, Deal Lock on. Next: Sri says it's rented to Priya.");
      go(res.data.link);
    };

    const logout = async () => {
      await api("/api/auth/logout", { method: "POST" });
      app.results.clear();
      app.inbox = null;
      await loadMe();
      toast("Logged out");
      go("#/login");
    };

    root.addEventListener("click", (event) => {
      const el = event.target.closest("[data-action]");
      if (!el) return;
      const action = el.dataset.action;
      if (action === "reset") reset();
      else if (action === "judge") judge(el);
      else if (action === "tour") startTour();
      else if (action === "stage") stage(el);
      else if (action === "switch") switchBroker();
      else if (action === "logout") logout();
      else if (action === "lock") lockNow();
    });
  },
};

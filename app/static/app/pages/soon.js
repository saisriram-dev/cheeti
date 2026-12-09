// Placeholders for screens that arrive in later updates: Deals, Privacy, Network, Stats, Talk.

import { emptyState, esc, icon } from "../ui.js";

const SOON = {
  deals: { title: "Deals", head: "Your <em>deals</em>", ico: "deals",
    say: "Track every deal and your commission, from first visit to token money.", href: "#/listings", label: "See my listings" },
  privacy: { title: "Privacy", head: "Private by <em>default</em>", ico: "shield",
    say: "Your listings are yours. Phone numbers are stored locked and shown masked like 98XXXXXX10.",
    sub: "The full privacy center (who sees what, PIN to reveal a number) is coming next.", href: "#/home", label: "Back to Home" },
  network: { title: "Network", head: "Broker <em>network</em>", ico: "network",
    say: "Co-broke with other brokers without showing them your inventory.", href: "#/home", label: "Back to Home" },
  stats: { title: "Stats", head: "Your <em>stats</em>", ico: "stats",
    say: "Listings, matches and deals over time, in one glance.", href: "#/listings", label: "See my listings" },
  talk: { title: "Talk mode", head: "Talk <em>mode</em>", ico: "talk",
    say: "Hands-free: talk to Cheeti like a colleague while you drive between sites.",
    sub: "For now, tap the big mic on Home to speak one listing at a time.", href: "#/home", label: "Speak a listing" },
};

export default {
  title: (route) => (SOON[route.name] || SOON.deals).title,
  back: (route) => (["privacy", "network", "stats"].includes(route.name) ? "#/more" : (route.name === "talk" ? "#/home" : null)),
  render({ root, route }) {
    const s = SOON[route.name] || SOON.deals;
    root.innerHTML = `
      <div class="max-w-2xl mx-auto">
        <div class="flex items-center gap-3">
          <span class="q-ico w-11 h-11 rounded-2xl bg-paper border border-slate-200 grid place-items-center flex-none">${icon(s.ico, "w-6 h-6")}</span>
          <h1 class="page-title" tabindex="-1" data-page-title>${s.head}</h1>
        </div>
        <p class="mt-2"><span class="tag tag-ink">Coming soon</span></p>
        <div class="mt-4">${emptyState({ eyebrow: "On the way", say: esc(s.say), sub: s.sub || "", href: s.href, label: s.label })}</div>
      </div>`;
  },
};

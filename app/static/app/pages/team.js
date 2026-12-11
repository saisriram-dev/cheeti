// #/team: Team plan. Dashboard, members (owner invites / removes), Team listings (everyone's active flats).

import { api, app, loadBilling } from "../api.js";
import { $, colourFor, confirmSheet, emptyState, errorState, esc, icon, initials, listingSummary, skeletonCards, toast } from "../ui.js";

const TABS = [["dash", "Dashboard"], ["members", "Members"], ["listings", "Team listings"]];
const STAGE = { new: "New", sent: "Sent", visit: "Visit", negotiating: "Negotiating", closed: "Closed", lost: "Lost" };
const rupees = (n) => `₹${Number(n || 0).toLocaleString("en-IN")}`;

function dashHTML(t) {
  const d = t.dashboard;
  return `<section class="card card-pad" aria-label="Team dashboard">
      <div class="grid grid-cols-2 gap-3">
        <div><p class="money-big !text-[30px] font-num">${esc(rupees(d.pipeline_expected))}</p><p class="text-xs font-semibold text-slate-600 mt-1">₹ in the team pipeline</p></div>
        <div><p class="money-big !text-[30px] font-num">${esc(rupees(d.earned_this_month))}</p><p class="text-xs font-semibold text-slate-600 mt-1">₹ earned this month</p></div>
      </div>
      <p class="eyebrow mt-4">Deals by stage</p>
      <div class="flex flex-wrap gap-1.5 mt-2">${Object.entries(d.deals_by_stage).map(([s, n]) => `<span class="tag tag-paper">${esc(STAGE[s] || s)} ${esc(n)}</span>`).join("")}</div>
    </section>`;
}

function membersHTML(t) {
  const owner = t.team.is_owner;
  const rows = t.members.map((m) => `<li class="team-member">
      <span class="avatar w-11 h-11 rounded-full flex items-center justify-center font-bold flex-none" style="background:${colourFor(m.name || "?")}" aria-hidden="true">${esc(initials(m.name))}</span>
      <span class="min-w-0 flex-1"><span class="block font-semibold">${esc(m.name)}${m.role === "owner" ? ' <span class="tag tag-saffron">Owner</span>' : ""}</span>
        <span class="block text-xs text-slate-600">${esc(m.listings)} listings · ${esc(m.deals)} open deals · ${esc(rupees(m.earned))} earned${m.phone_masked ? ` · <span class="font-num">${esc(m.phone_masked)}</span>` : ""}</span></span>
      ${owner && m.role !== "owner" ? `<button type="button" class="btn-outline btn-sm" data-remove="${esc(m.id)}" aria-label="Remove ${esc(m.name)}">Remove</button>` : ""}
    </li>`).join("");
  const room = t.team.max_members - t.members.length - t.team.pending_invites;
  const invite = owner ? `<form class="card card-pad" data-invite aria-label="Invite a broker">
      <label for="team-phone" class="text-sm font-semibold">Invite a broker by phone</label>
      <div class="mt-2 flex gap-2">
        <input id="team-phone" class="field flex-1" type="tel" inputmode="numeric" autocomplete="off" placeholder="98765 43210" ${room > 0 ? "" : "disabled"}>
        <button type="submit" class="btn-ink btn-sm" ${room > 0 ? "" : "disabled"}>Invite</button>
      </div>
      <p class="text-sm text-slate-600 mt-2" aria-live="polite" data-invite-out>${room > 0 ? `${room} seat${room === 1 ? "" : "s"} left (up to ${t.team.max_members} brokers). Only a scrambled form of the number is stored.` : `Your team is full (${t.team.max_members} brokers).`}</p>
    </form>` : "";
  return `<ul class="card team-list" aria-label="Team members">${rows}</ul>${invite}`;
}

function listingsHTML(list) {
  if (!list.length) return emptyState({ say: "No active listings in the team yet.", href: "#/home", label: "Speak a listing" });
  return `<ul class="stack">${list.map((L) => {
    const s = listingSummary(L);
    return `<li class="card card-pad"><p class="font-semibold">${esc(s.what)}</p><p class="text-sm">${esc(s.price)} · ${esc(s.deal)}</p>
      <p class="text-xs text-slate-600 mt-1">${esc(L.id)} · ${esc(L.broker_name)}${L.owner_name ? ` · owner ${esc(L.owner_name)}` : ""}${L.phone_masked ? ` · <span class="font-num">${esc(L.phone_masked)}</span>` : ""}</p></li>`;
  }).join("")}</ul>`;
}

export default {
  title: "Team",
  async render({ root, alive }) {
    let tab = "dash";
    let data = null;
    root.innerHTML = `<div class="max-w-3xl mx-auto stack"><h1 class="page-title" tabindex="-1" data-page-title>Your <em>team</em></h1><div data-body>${skeletonCards(2)}</div></div>`;
    const body = $("[data-body]", root);
    const joinId = (location.hash.split("?join=")[1] || "").split("&")[0];

    const noTeam = async () => {
      if (!app.billing) await loadBilling();
      const p = app.billing && app.billing.plan;
      const join = joinId ? `<section class="card card-pad"><p class="guide-say">You were invited to a team.</p><button type="button" class="btn-solid mt-4" data-action="join">Join team</button></section>` : "";
      if (p && p.plan === "team" && !p.member_of) {
        body.innerHTML = `${join}<form class="card card-pad" data-create aria-label="Name your team">
            <label for="team-name" class="text-sm font-semibold">Name your team</label>
            <div class="mt-2 flex gap-2"><input id="team-name" class="field flex-1" maxlength="60" placeholder="Ravi Realty team" autofocus><button type="submit" class="btn-solid btn-sm">Create</button></div>
          </form>`;
      } else {
        body.innerHTML = join + emptyState({ eyebrow: "Team plan", say: "Up to 5 brokers, one shared inventory and one dashboard.", sub: "Teams come with the Team plan.", href: "#/plans", label: "See plans" });
      }
    };

    const paint = async () => {
      if (!data.team) { await noTeam(); return; }
      body.innerHTML = `
        <p class="text-sm text-slate-600">${esc(data.team.name)} · ${esc(data.members.length)} of ${esc(data.team.max_members)} brokers</p>
        <div class="seg seg-3 mt-3" role="tablist" aria-label="Team views">${TABS.map(([k, label]) => `<button type="button" role="tab" aria-selected="${tab === k}" data-tab="${k}">${esc(label)}</button>`).join("")}</div>
        <div class="stack mt-4" data-tab-body>${tab === "dash" ? dashHTML(data) : tab === "members" ? membersHTML(data) : skeletonCards(2)}</div>`;
      if (tab === "listings") {
        const res = await api("/api/team/listings");
        if (!alive() || tab !== "listings") return;
        $("[data-tab-body]", root).innerHTML = res.ok ? listingsHTML(res.data) : errorState(res.error);
      }
    };

    const load = async () => {
      const res = await api("/api/team");
      if (!alive()) return;
      if (!res.ok) { body.innerHTML = errorState(res.error); return; }
      data = res.data;
      await paint();
    };

    root.addEventListener("click", async (event) => {
      const el = event.target.closest("[data-tab], [data-remove], [data-action]");
      if (!el) return;
      if (el.dataset.tab) { tab = el.dataset.tab; paint(); return; }
      if (el.dataset.action === "retry") { load(); return; }
      if (el.dataset.action === "join") {
        const res = await api(`/api/team/join/${encodeURIComponent(joinId)}`, { method: "POST" });
        if (!res.ok) { toast(res.error); return; }
        toast("You joined the team");
        history.replaceState(null, "", "/app#/team");
        await loadBilling();
        data = res.data;
        paint();
        return;
      }
      if (el.dataset.remove) {
        const ok = await confirmSheet({ title: "Remove from team?", text: "They keep their own listings and clients. They stop seeing the team's.", yes: "Remove", danger: true });
        if (!ok) return;
        const res = await api(`/api/team/members/${encodeURIComponent(el.dataset.remove)}`, { method: "DELETE" });
        if (!res.ok) { toast(res.error); return; }
        data = res.data;
        toast("Removed");
        paint();
      }
    });

    root.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (event.target.closest("[data-create]")) {
        const res = await api("/api/team", { method: "POST", body: { name: $("#team-name", root).value } });
        if (!res.ok) { toast(res.error); return; }
        data = res.data;
        toast("Team created");
        paint();
      } else if (event.target.closest("[data-invite]")) {
        const input = $("#team-phone", root);
        const res = await api("/api/team/invite", { method: "POST", body: { phone: input.value } });
        if (!res.ok) { $("[data-invite-out]", root).textContent = res.error; return; }
        input.value = "";
        toast(`Invite ${res.data.invite_id} sent to ${res.data.phone_masked}`);
        const link = `${location.origin}${res.data.join_url}`;
        try { await navigator.clipboard.writeText(link); toast("Join link copied: send it on WhatsApp"); } catch (_) { /* clipboard blocked */ }
        load();
      }
    });

    await load();
  },
};

// The app frame: top bar, slim "Demo account" banner, bottom tabs (phone), side nav (desktop).

import { app, live, shortName } from "../api.js";
import { $, esc, icon, sheet } from "../ui.js";
import { THEMES, setTheme, themePref } from "../lib/theme.js";

const TABS = [
  ["home", "Home", "home"],
  ["listings", "Listings", "list"],
  ["clients", "Clients", "users"],
  ["deals", "Deals", "deals"],
  ["more", "More", "more"],
];
const SIDE_EXTRA = [
  ["ask", "Ask inventory", "ask"],
  ["inbox", "Group inbox", "inbox"],
  ["update", "Update by voice", "bolt"],
];
const SIDE_MORE = [
  ["privacy", "Privacy", "shield"],
  ["network", "Network", "network"],
  ["trust", "Trust & payments", "shield"],
  ["settings", "Settings", "gear"],
];
const WORDMARK = `
  <svg viewBox="0 0 32 32" class="w-7 h-7 flex-none" aria-hidden="true">
    <path d="M7 3h18v24l-3-2-3 2-3-2-3 2-3-2-3 2z" fill="#FFFDF8" stroke="#16130F" stroke-width="2" stroke-linejoin="round"/>
    <path d="M11 10h10M11 14h10M11 18h6" stroke="#16130F" stroke-width="2" stroke-linecap="round"/>
    <circle cx="22" cy="21" r="4" fill="#FF4A1C"/>
  </svg>`;

let current = { route: null, page: null };
const BARE = ["welcome", "login"];   // full-screen pages: no tabs

function modeBadge() {
  const on = live();
  const tip = on ? "Live · Sarvam voice" : "Demo mode · browser voice + samples. Add a Sarvam key for Telugu voice.";
  return `<span class="badge" role="status" title="${esc(tip)}"><span class="dot ${on ? "dot-live" : "dot-demo"}" aria-hidden="true"></span>${on ? "Live" : "Demo"}</span>`;
}

function topBar(route, page) {
  const me = app.me;
  const back = page && page.back ? (typeof page.back === "function" ? page.back(route) : page.back) : null;
  const left = back
    ? `<a href="${esc(back)}" class="top-back" aria-label="Back">${icon("back", "w-6 h-6")}</a>`
    : `<a href="#/home" class="wordmark" aria-label="Cheeti home">${WORDMARK}<span class="wordmark-name">Cheeti</span></a>`;
  const who = me ? `<div class="top-who"><b>${esc(shortName(me))}</b><span>${esc(me.city || "")}${me.is_demo ? " · demo" : ""}</span></div>` : '<div class="top-who"></div>';
  return `
    <div class="topbar-row">
      ${left}
      ${who}
      <div class="top-end">
        ${modeBadge()}
        ${themeButton()}
        <button type="button" class="top-bell" data-bell aria-label="Notifications">${icon("bell", "w-5 h-5")}<span class="nav-badge" data-bell-count hidden></span></button>
        <a href="#/privacy" class="top-lock" aria-label="Private by default: your listings are yours. Open Privacy.">${icon("lock", "w-4 h-4")}<span class="lbl">Private</span></a>
      </div>
    </div>`;
}

/** Light / dark / system in one tap (the same choice as Settings). */
function themeButton() {
  const at = Math.max(0, THEMES.findIndex((t) => t[0] === themePref()));
  const [, label, ico] = THEMES[at];
  const next = THEMES[(at + 1) % THEMES.length];
  return `<button type="button" class="top-theme" data-theme-cycle aria-label="Theme: ${label}. Switch to ${next[1]}">${icon(ico, "w-5 h-5")}</button>`;
}

document.addEventListener("click", (event) => {
  const btn = event.target instanceof Element ? event.target.closest("[data-theme-cycle]") : null;
  if (!btn) return;
  const at = Math.max(0, THEMES.findIndex((t) => t[0] === themePref()));
  setTheme(THEMES[(at + 1) % THEMES.length][0]);
  const fresh = document.createElement("div");
  fresh.innerHTML = themeButton();
  btn.setAttribute("aria-label", fresh.firstChild.getAttribute("aria-label"));
  btn.innerHTML = fresh.firstChild.innerHTML;
});

/** Where a "requests waiting" badge goes: the More tab and the Network side link. */
const BADGED = ["more", "network"];
const badgeSlot = (name) => (BADGED.includes(name) ? `<span class="nav-badge" data-badge hidden></span>` : "");

function tabLink([name, label, ico], active, cls) {
  const on = name === active;
  return `<a href="#/${name}" class="${cls}" ${on ? 'aria-current="page"' : ""}>${icon(ico)}<span>${esc(label)}</span>${badgeSlot(name)}</a>`;
}

/** Show how many network requests / counter offers wait for my answer (no redraw of the frame). */
export function paintBadges() {
  const n = app.network || {};
  const unread = Number(n.unread_notifications || 0);
  for (const el of document.querySelectorAll("[data-bell-count]")) {
    el.hidden = !unread;
    el.textContent = unread > 9 ? "9+" : String(unread);
    el.closest("[data-bell]").setAttribute("aria-label", unread ? `Notifications, ${unread} new` : "Notifications");
  }
  const waiting = Number(n.incoming_requests || 0) + Number(n.counter_offers || 0);
  for (const el of document.querySelectorAll("[data-badge]")) {
    el.hidden = !waiting;
    el.textContent = waiting > 9 ? "9+" : String(waiting);
    const link = el.closest("a");
    if (link) {
      const base = link.querySelector("span:not([data-badge])").textContent;
      link.setAttribute("aria-label", waiting ? `${base}, ${waiting} network answer${waiting === 1 ? "" : "s"} waiting for you` : base);
    }
  }
}

function sideNav(active, routeName) {
  const link = (item, isOn) => `<a href="#/${item[0]}" class="side-link" ${isOn ? 'aria-current="page"' : ""}>${icon(item[2])}<span>${esc(item[1])}</span>${item[0] === "network" ? badgeSlot("network") : ""}</a>`;
  return `
    <a href="#/home" class="wordmark" aria-label="Cheeti home">${WORDMARK}<span class="wordmark-name">Cheeti</span><span class="wordmark-te" lang="te">చీటీ</span></a>
    ${TABS.map((t) => link(t, t[0] === routeName || (t[0] === active && !SIDE_EXTRA.concat(SIDE_MORE).some((x) => x[0] === routeName)))).join("")}
    <p class="side-sep">Tools</p>
    ${SIDE_EXTRA.map((t) => link(t, t[0] === routeName)).join("")}
    <p class="side-sep">Account</p>
    ${SIDE_MORE.map((t) => link(t, t[0] === routeName)).join("")}
    <a href="#/home" class="side-cta" data-side-cta><span class="side-bars" aria-hidden="true">${"<i></i>".repeat(18)}</span><b>Speak a listing</b><span>Tap the mic, talk, done.</span></a>
    <p class="side-foot">${icon("lock", "w-3.5 h-3.5 inline -mt-0.5")} Private by default. Your listings are yours.</p>`;
}

/* Phone / tablet (the tab bar shows below 1024px): "More" opens a sheet with EVERY sidebar
   item, built from the same lists, so nothing on the desktop sidebar is out of reach. */
const TAB_BAR = window.matchMedia("(max-width: 1023.98px)");

function moreSheetBody(routeName) {
  const tile = ([name, label, ico]) => `<a href="#/${name}" class="more-tile" data-sheet-close ${name === routeName ? 'aria-current="page"' : ""}>${icon(ico, "w-6 h-6")}<span>${esc(label)}</span>${name === "network" ? badgeSlot("network") : ""}</a>`;
  const group = (title, items) => `<p class="more-sep">${esc(title)}</p><div class="more-grid">${items.map(tile).join("")}</div>`;
  return `<nav aria-label="Everything in Cheeti">
      ${group("Main", TABS.filter((t) => t[0] !== "more"))}
      ${group("Tools", SIDE_EXTRA)}
      ${group("Account", SIDE_MORE)}
      <a href="#/more" class="menu-item mt-4" data-sheet-close><span class="m-ico">${icon("more", "w-5 h-5")}</span><span class="min-w-0"><span class="block">All of More</span><span class="m-sub">Plan, team, stats, lock, demo controls, log out</span></span><span class="chev">${icon("chev", "w-5 h-5")}</span></a>
    </nav>`;
}

export function openMoreSheet() {
  sheet({ title: "More", label: "Everything in Cheeti", body: moreSheetBody(current.route ? current.route.name : "home") });
  paintBadges();
}

document.addEventListener("click", (event) => {
  const tab = event.target instanceof Element ? event.target.closest('#tabbar a[href="#/more"]') : null;
  if (!tab || !TAB_BAR.matches || event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;
  event.preventDefault();
  openMoreSheet();
});

function banner() {
  const box = $("#banner");
  const show = Boolean(app.me && app.me.via_default) && !BARE.includes(current.route && current.route.name);
  box.hidden = !show;
  box.innerHTML = show ? `<span>Demo account · ${esc(shortName())} (demo)</span><a href="#/login">Log in</a>` : "";
}

/** Redraw the frame for a route (called on every page change and when the broker changes). */
export function drawShell(route = current.route, page = current.page) {
  current = { route, page };
  const name = route ? route.name : "home";
  const bare = BARE.includes(name);
  const active = route ? route.tab : "home";
  $("#topbar").innerHTML = topBar(route, page);
  $("#tabbar").hidden = bare;
  $("#sidenav").hidden = bare;
  document.body.classList.toggle("is-bare", bare);
  $("#tabbar").innerHTML = TABS.map((t) => tabLink(t, active, "tab")).join("");
  $("#sidenav").innerHTML = sideNav(active, name);
  banner();
  paintBadges();
}

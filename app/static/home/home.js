// Cheeti landing page "/" (F15): theme toggle, nav, phone menu and the small live pieces (pipeline terminal, hero
// waveform, sticky story, counters, code typing, cursor spotlight, card glow, pricing period, workspace dock).
// No libraries. Everything stays still under prefers-reduced-motion; loops run only while on screen and the tab is
// visible. app.js and fx.js never depend on this file.
(() => {
  "use strict";

  const html = document.documentElement;
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const media = (q) => window.matchMedia(q);
  // Phones ("lp-lite", set by the head script in index.html) take the still path too: no loops, no typing.
  const reduced = media("(prefers-reduced-motion: reduce)").matches || html.classList.contains("lp-lite");
  const fine = media("(hover: hover) and (pointer: fine)").matches;
  const hasIO = "IntersectionObserver" in window;

  /** Call fn(isOnScreen) whenever el enters or leaves the viewport. */
  function watch(el, fn, rootMargin = "0px") {
    if (!el) return;
    if (!hasIO) { fn(true); return; }
    new IntersectionObserver((entries) => entries.forEach((e) => fn(e.isIntersecting)), { rootMargin }).observe(el);
  }

  /** Call fn once, the first time el is well inside the viewport. */
  function once(el, fn, rootMargin = "0px 0px -12% 0px") {
    if (!el) return;
    if (!hasIO) { fn(); return; }
    const io = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      io.disconnect();
      fn();
    }, { rootMargin });
    io.observe(el);
  }

  // ---------------------------------------------------------------- theme: system -> light -> dark

  const KEY = "cheeti.theme";
  const ORDER = ["system", "light", "dark"];
  const NAMES = { system: "same as your device", light: "light", dark: "dark" };
  const valid = (v) => (ORDER.includes(v) ? v : "system");

  function labelThemeButtons(pref) {
    const next = ORDER[(ORDER.indexOf(pref) + 1) % ORDER.length];
    $$("[data-theme-toggle]").forEach((btn) => {
      btn.setAttribute("aria-label", `Theme: ${NAMES[pref]}. Switch to ${NAMES[next]}`);
      btn.title = `Theme: ${NAMES[pref]}`;
    });
  }

  /** Same storage key and values as /app (lib/theme.js), so the choice carries over. */
  function setTheme(pref, save) {
    html.dataset.themePref = pref;
    if (typeof window.cheetiPaintTheme === "function") window.cheetiPaintTheme();
    if (save) { try { localStorage.setItem(KEY, pref); } catch (_) { /* private mode: this visit only */ } }
    labelThemeButtons(pref);
  }

  function initTheme() {
    labelThemeButtons(valid(html.dataset.themePref));
    $$("[data-theme-toggle]").forEach((btn) => btn.addEventListener("click", () => {
      const now = valid(html.dataset.themePref);
      setTheme(ORDER[(ORDER.indexOf(now) + 1) % ORDER.length], true);
    }));
    window.addEventListener("storage", (e) => { if (e.key === KEY) setTheme(valid(e.newValue), false); });
  }

  // ---------------------------------------------------------------- nav + phone menu

  function initNav() {
    const nav = $("#nav");
    const btn = $(".lp-menu");
    const sheet = $("#lp-sheet");
    if (!nav) return;
    let ticking = false;
    const paint = () => {
      ticking = false;
      nav.classList.toggle("is-scrolled", window.scrollY > 8 || Boolean(sheet && !sheet.hidden));
    };
    window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(paint); } }, { passive: true });
    paint();
    if (!btn || !sheet) return;

    const setOpen = (open, moveFocus) => {
      sheet.hidden = !open;
      btn.setAttribute("aria-expanded", String(open));
      btn.setAttribute("aria-label", open ? "Close the menu" : "Open the menu");
      paint();
      if (moveFocus) (open ? $("a, button", sheet) : btn).focus();
    };
    btn.addEventListener("click", () => setOpen(sheet.hidden, true));
    sheet.addEventListener("click", (e) => { if (e.target.closest("a, button")) setOpen(false, false); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !sheet.hidden) setOpen(false, true); });
    document.addEventListener("pointerdown", (e) => {
      if (!sheet.hidden && !sheet.contains(e.target) && !btn.contains(e.target)) setOpen(false, false);
    });
    media("(min-width: 1100px)").addEventListener("change", (e) => { if (e.matches) setOpen(false, false); });
  }

  // ---------------------------------------------------------------- on-screen flags for CSS

  function initViews() {
    $$("[data-live]").forEach((el) => watch(el, (on) => el.classList.toggle("is-live", on), "60px 0px"));
    $$("[data-io]").forEach((el) => once(el, () => el.classList.add("in-view")));
    // Phones: the workspace tab bar docks only while the workspace is on screen.
    const app = $("#app");
    if (!app || !hasIO) { document.body.classList.add("ws-on"); return; }
    watch(app, (on) => document.body.classList.toggle("ws-on", on), "-35% 0px -35% 0px");
  }

  // ---------------------------------------------------------------- hero: the pipeline terminal types on a loop

  function initTerminal() {
    const term = $("[data-term]");
    if (!term) return;
    let at = 450;
    $$(".tl", term).forEach((line) => {
      const n = Math.max(4, line.textContent.length);
      line.style.setProperty("--n", String(n));
      line.style.setProperty("--d", `${at}ms`);
      at += n * 24 + 360;
    });
    if (reduced) return;
    const total = at + 2800;
    let timer = 0;
    let onScreen = true;
    const cycle = () => {
      term.classList.remove("is-typing");
      void term.offsetWidth;                  // restart the CSS animations
      term.classList.add("is-typing");
      timer = window.setTimeout(cycle, total);
    };
    const sync = () => {
      window.clearTimeout(timer);
      if (onScreen && !document.hidden) cycle();
    };
    watch($("#top"), (on) => { onScreen = on; sync(); });
    document.addEventListener("visibilitychange", sync);
  }

  // ---------------------------------------------------------------- hero: canvas waveform (breathes; spikes while listening)

  function initWave() {
    const canvas = $(".lp-wave");
    if (!canvas || !canvas.getContext) return;
    const ctx = canvas.getContext("2d");
    let w = 0;
    let h = 0;
    let raf = 0;
    let last = 0;
    let t = 0;
    let amp = 0.34;
    let spike = 0;
    let listening = false;
    let onScreen = true;

    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      if (!w || !h) return;
      const dark = html.dataset.theme === "dark";
      const grad = ctx.createLinearGradient(0, 0, w, 0);
      grad.addColorStop(0, "#FFB21E");
      grad.addColorStop(1, "#FF4A1C");
      ctx.strokeStyle = grad;
      ctx.lineCap = "round";
      const mid = h / 2;
      for (let k = 0; k < 4; k += 1) {
        ctx.globalAlpha = (dark ? 0.62 : 0.46) * (1 - k * 0.2);
        ctx.lineWidth = k === 0 ? 2.2 : 1.2;
        ctx.beginPath();
        for (let x = 0; x <= w; x += 4) {
          const p = x / w;
          const taper = Math.sin(Math.PI * p);
          const a = Math.sin(p * (8 + k * 2.4) + t * (1.3 + k * 0.33) + k) * 0.62;
          const b = Math.sin(p * 23 - t * 2.2 + k * 1.7) * 0.38 * (0.35 + amp);
          const y = mid + taper * amp * h * 0.42 * (a + b);
          if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
    };

    const size = () => {
      const box = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = box.width;
      h = box.height;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (!raf) draw();
    };

    const frame = (now) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min(64, last ? now - last : 16);
      last = now;
      t += dt / 1000;
      spike = listening ? Math.max(spike * 0.985, 0.55) : spike * 0.96;
      const target = 0.3 + 0.08 * Math.sin(t * 0.9) + spike;
      amp += (target - amp) * 0.07;
      draw();
    };
    const run = () => {
      const want = onScreen && !document.hidden && !reduced;
      if (want && !raf) { last = 0; raf = requestAnimationFrame(frame); }
      if (!want && raf) { cancelAnimationFrame(raf); raf = 0; }
    };

    if ("ResizeObserver" in window) new ResizeObserver(size).observe(canvas); else size();
    document.addEventListener("cheeti:listening", (e) => {
      listening = Boolean(e.detail && e.detail.on);
      if (listening) spike = 1;
    });
    new MutationObserver(() => { if (!raf) draw(); }).observe(html, { attributes: true, attributeFilter: ["data-theme"] });
    watch($("#top"), (on) => { onScreen = on; run(); });
    document.addEventListener("visibilitychange", run);
  }

  // ---------------------------------------------------------------- Speak · Check · Send: sticky story on desktop

  function scrollToY(y) {
    if (window.cheetiFx && typeof window.cheetiFx.scrollToY === "function" && window.cheetiFx.scrollToY(y)) return;
    window.scrollTo({ top: y, behavior: reduced ? "auto" : "smooth" });
  }

  function initStory() {
    const track = $("[data-lp-story]");
    if (!track) return;
    const acts = $$(".lp-act", track);
    const fill = $(".lp-rail-fill", track);
    const buttons = $$("[data-goto-act]", track);
    const wide = media("(min-width: 1100px)");
    let pinned = false;
    let now = -1;
    let ticking = false;

    const show = (i) => {
      if (i === now) return;
      now = i;
      acts.forEach((act, k) => act.classList.toggle("is-on", k === i));
      buttons.forEach((b, k) => { if (k === i) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current"); });
    };
    const range = () => Math.max(1, track.offsetHeight - window.innerHeight);
    const measure = () => {
      ticking = false;
      if (!pinned) return;
      const p = Math.min(1, Math.max(0, -track.getBoundingClientRect().top / range()));
      if (fill) fill.style.setProperty("--p", p.toFixed(4));
      show(Math.min(acts.length - 1, Math.floor(p * acts.length)));
    };
    const onScroll = () => { if (!ticking) { ticking = true; requestAnimationFrame(measure); } };
    const mode = () => {
      pinned = wide.matches && !reduced;
      track.classList.toggle("is-pinned", pinned);
      now = -1;
      if (pinned) measure(); else acts.forEach((act) => act.classList.remove("is-on"));
    };

    // Phones and tablets: each card's little loop runs only while that card is on screen.
    acts.forEach((act) => watch(act, (on) => { if (!pinned) act.classList.toggle("is-on", on); }));
    buttons.forEach((b) => b.addEventListener("click", () => {
      const i = Number(b.dataset.gotoAct) || 0;
      const top = track.getBoundingClientRect().top + window.scrollY;
      scrollToY(top + range() * ((i + 0.5) / acts.length));
    }));
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    wide.addEventListener("change", mode);
    mode();
  }

  // ---------------------------------------------------------------- real numbers count up once

  function initCounters() {
    if (reduced) return;
    $$("[data-lp-count]").forEach((el) => {
      const to = parseFloat(el.dataset.lpCount);
      const dec = Number(el.dataset.dec || 0);
      if (!(to > 0)) return;
      const fmt = (v) => v.toLocaleString("en-IN", { minimumFractionDigits: dec, maximumFractionDigits: dec });
      el.textContent = fmt(0);
      once(el, () => {
        const start = performance.now();
        const step = (time) => {
          const k = Math.min(1, (time - start) / 1100);
          el.textContent = fmt(k >= 1 ? to : to * (1 - 2 ** (-10 * k)));
          if (k < 1) requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
      });
    });
  }

  // ---------------------------------------------------------------- the listing JSON types itself in

  function initCode() {
    $$("[data-typing]").forEach((fig) => {
      let at = 0;
      $$(".cl", fig).forEach((line) => {
        const n = Math.max(2, line.textContent.length);
        line.style.setProperty("--n", String(n));
        line.style.setProperty("--d", `${at}ms`);
        at += n * 3 + 40;
      });
      if (reduced) return;
      fig.classList.add("is-armed");
      once(fig, () => fig.classList.add("is-typing"), "0px 0px -18% 0px");
    });
  }

  // ---------------------------------------------------------------- pointer: spotlight, card glow + 3° tilt

  function initPointer() {
    if (!fine) return;
    const spot = $(".lp-spot");
    if (spot && !reduced) {
      let x = 0;
      let y = 0;
      let raf = 0;
      const move = () => { raf = 0; spot.style.transform = `translate3d(${x}px, ${y}px, 0)`; };
      window.addEventListener("pointermove", (e) => {
        if (e.pointerType && e.pointerType !== "mouse") return;
        x = e.clientX;
        y = e.clientY;
        html.classList.add("has-spot");
        if (!raf) raf = requestAnimationFrame(move);
      }, { passive: true });
      html.addEventListener("pointerleave", () => html.classList.remove("has-spot"));
    }
    $$("[data-tilt]").forEach((card) => {
      card.addEventListener("pointermove", (e) => {
        const box = card.getBoundingClientRect();
        const px = (e.clientX - box.left) / box.width;
        const py = (e.clientY - box.top) / box.height;
        card.style.setProperty("--mx", `${(px * 100).toFixed(1)}%`);
        card.style.setProperty("--my", `${(py * 100).toFixed(1)}%`);
        if (reduced) return;
        card.style.setProperty("--ry", `${((px - 0.5) * 6).toFixed(2)}deg`);
        card.style.setProperty("--rx", `${((0.5 - py) * 6).toFixed(2)}deg`);
      });
      card.addEventListener("pointerleave", () => {
        card.style.setProperty("--rx", "0deg");
        card.style.setProperty("--ry", "0deg");
      });
    });
  }

  // ---------------------------------------------------------------- play: cursor, mic bars, headline wave, tap pings

  const MIC = "#mic, #bar-mic, #hero-mic, #ask-mic, #update-mic, #say-fix, .lp-mic, .mic-btn, .mini-mic";
  const CURSOR = [[MIC, "Speak", "is-mic"], ['a[href^="/app"]', "Open", "is-open"], ["a, button, label, summary, [role='tab']", "", "is-link"]];

  /** Mouse only: a tomato dot + a lagging ring that grows on links and says "Speak" over every mic. */
  function initCursor() {
    if (!fine || reduced) return;
    const dot = document.createElement("div");
    const ring = document.createElement("div");
    dot.className = "cur-dot";
    ring.className = "cur-ring";
    [dot, ring].forEach((el) => { el.setAttribute("aria-hidden", "true"); document.body.appendChild(el); });
    html.classList.add("has-cursor");
    let x = -99, y = -99, rx = x, ry = y, raf = 0, last = null, mode = "";
    const paint = () => {
      rx += (x - rx) * 0.18;
      ry += (y - ry) * 0.18;
      dot.style.transform = `translate3d(${x}px,${y}px,0)`;
      ring.style.transform = `translate3d(${rx.toFixed(1)}px,${ry.toFixed(1)}px,0)`;
      raf = Math.abs(x - rx) + Math.abs(y - ry) > 0.3 ? requestAnimationFrame(paint) : 0;
    };
    const show = (on) => { dot.style.opacity = on ? "1" : "0"; ring.style.opacity = on ? "1" : "0"; };
    document.addEventListener("pointermove", (e) => {
      if (e.pointerType && e.pointerType !== "mouse") return;
      x = e.clientX;
      y = e.clientY;
      show(true);
      if (!raf) raf = requestAnimationFrame(paint);
      const t = e.target instanceof Element ? e.target : null;
      if (t === last) return;
      last = t;
      let next = "", label = "";
      if (t && t.closest("input, textarea, select")) next = "is-text";
      else for (const [sel, text, cls] of CURSOR) { if (t && t.closest(sel)) { next = cls; label = text; break; } }
      if (next !== mode) { if (mode) ring.classList.remove(mode); if (next) ring.classList.add(next); mode = next; }
      ring.textContent = label;
    }, { passive: true });
    document.addEventListener("pointerdown", () => ring.classList.add("is-down"), { passive: true });
    document.addEventListener("pointerup", () => ring.classList.remove("is-down"), { passive: true });
    html.addEventListener("pointerleave", () => show(false));
  }

  /** The mic pattern: bars breathe, swell near the cursor, drift as it moves sideways, and swell while the mic listens. */
  function initBars() {
    if (reduced) return;
    let loud = 0;
    let scrolledAt = 0;   // bars hold still while the page scrolls, so scrolling never waits on them
    document.addEventListener("cheeti:listening", (e) => { loud = e.detail && e.detail.on ? 1 : 0; });
    window.addEventListener("scroll", () => { scrolledAt = performance.now(); }, { passive: true });
    $$("[data-bars]").forEach((field) => {
      const host = field.parentElement;
      const bars = $$("i", field);
      const n = bars.length;
      let target = 0.5, at = 0.5, want = 0, near = 0, level = 0, time = 0, prev = 0, visible = false, raf = 0;
      host.addEventListener("pointermove", (e) => {
        const box = host.getBoundingClientRect();
        target = Math.min(1, Math.max(0, (e.clientX - box.left) / box.width));
        want = 1;
      }, { passive: true });
      host.addEventListener("pointerleave", () => { want = 0; });
      const frame = (now) => {
        raf = 0;
        if (!visible || document.hidden) return;
        if (now - scrolledAt < 160) { prev = now; raf = requestAnimationFrame(frame); return; }
        time += Math.min(0.05, (now - (prev || now)) / 1000);
        prev = now;
        at += (target - at) * 0.08;
        near += (want - near) * 0.06;
        level += (loud - level) * 0.1;
        for (let i = 0; i < n; i += 1) {
          const pos = i / (n - 1);
          const bump = Math.exp(-((pos - at) ** 2) / 0.008) * near;
          const voice = level * (0.5 + 0.5 * Math.sin(time * 9 + i * 1.7)) * 0.6;
          bars[i].style.transform = `scaleY(${(0.42 + 0.18 * Math.sin(time * 1.5 + i * 0.32) + bump * 0.6 + voice).toFixed(3)})`;
          bars[i].style.opacity = (0.22 + bump * 0.5 + level * 0.25).toFixed(3);
        }
        field.style.transform = `translate3d(${((at - 0.5) * -46 * near).toFixed(1)}px,0,0)`;
        raf = requestAnimationFrame(frame);
      };
      const run = () => { if (visible && !raf && !document.hidden) { prev = 0; raf = requestAnimationFrame(frame); } };
      watch(host, (on) => { visible = on; run(); });
      document.addEventListener("visibilitychange", run);
    });
  }

  /** The headline is a sound wave too: letters near the cursor lift a little. */
  function initHeadWave() {
    const h1 = $("#hero-title");
    if (!h1 || !fine || reduced) return;
    const letters = $$(".hl, .hs", h1);
    let spots = [];
    const measure = () => {
      spots = letters.map((el) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; });
    };
    h1.addEventListener("pointermove", (e) => {
      if (!spots.length) measure();
      letters.forEach((el, i) => {
        const d = Math.hypot(e.clientX - spots[i][0], (e.clientY - spots[i][1]) * 1.6);
        el.style.setProperty("--lift", Math.exp(-(d * d) / 9000).toFixed(3));
      });
    }, { passive: true });
    h1.addEventListener("pointerleave", () => { letters.forEach((el) => el.style.setProperty("--lift", "0")); spots = []; });
    window.addEventListener("scroll", () => { spots = []; }, { passive: true });
    window.addEventListener("resize", () => { spots = []; });
  }

  /** A ring goes out from every tap on something you can press (saffron for mics). */
  function initPings() {
    if (reduced) return;
    document.addEventListener("pointerdown", (e) => {
      const hit = e.target instanceof Element ? e.target.closest("a, button, label, [role='tab']") : null;
      if (!hit) return;
      const ping = document.createElement("span");
      ping.className = `lp-ping${hit.closest(MIC) ? " is-mic" : ""}`;
      ping.setAttribute("aria-hidden", "true");
      ping.style.left = `${e.clientX}px`;
      ping.style.top = `${e.clientY}px`;
      document.body.appendChild(ping);
      setTimeout(() => ping.remove(), 1100);
    }, { passive: true });
  }

  // ---------------------------------------------------------------- pricing: monthly / yearly (app/plans.py has both)

  function initPeriod() {
    const buttons = $$("[data-period-btn]");
    buttons.forEach((btn) => btn.addEventListener("click", () => {
      const period = btn.dataset.periodBtn;
      buttons.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      $$("[data-period]").forEach((el) => { el.hidden = el.dataset.period !== period; });
    }));
  }

  function boot() {
    if (!reduced) html.classList.add("js-motion");
    const parts = [initTheme, initNav, initViews, initTerminal, initWave, initStory, initCounters, initCode, initPointer, initPeriod,
      initCursor, initBars, initHeadWave, initPings];
    parts.forEach((part) => {
      try { part(); } catch (err) { console.warn(`[cheeti home] ${part.name} skipped:`, err); }
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();

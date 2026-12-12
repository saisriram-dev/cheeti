// Cheeti motion layer (optional): GSAP 3.13 (ScrollTrigger, SplitText, Flip), all pinned on jsDelivr.
// Landing (F15): section titles mask up line by line, cards fade up 40 ms apart (or genie in via CSS scroll timelines),
// primary buttons and mics are magnetic, the footer word fills as you reach it. Scrolling itself stays native.
// Workspace: the tab pill slides (Flip), new results wipe in, chips and matches rise, group-inbox reposts merge,
// today's brief bars move while it speaks, a saved listing genies into "My inventory".
// Only transform, opacity and clip-path animate; one easing family; nothing bounces. With reduced motion, a missing
// CDN or any error the page gets "no-fx": every element shows in its final state and the app stays fully usable.
// app.js and home.js never depend on this file; app.js only emits events (cheeti:render, :tab, :saved, :brief).
(() => {
  "use strict";

  const html = document.documentElement;
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const clamp = (v, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v));
  const some = (list) => (list && list.length ? list : null);
  const EASE = "expo.out";
  const STRIPS = 12;

  /** Switch motion off: show everything, untouched. */
  function noFx(reason) {
    if (reason) console.info("[cheeti fx] off:", reason);
    html.classList.remove("fx-pending", "fx-ready");
    html.classList.add("no-fx");
  }

  if (html.classList.contains("no-fx")) { noFx(); return; }
  const g = window.gsap;
  const ST = window.ScrollTrigger;
  const Split = window.SplitText;
  const Flip = window.Flip;
  if (!g || !ST || !Split || !Flip) { noFx("libraries did not load"); return; }
  g.registerPlugin(ST, Split, Flip);

  let lenis = null;
  let ctx = null;
  const splits = [];
  const finePointer = () => window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  // ---------------------------------------------------------------- scrolling: native, never Lenis
  // Lenis moved the page from the main thread, so every busy frame (reveals, canvas, bars) showed as a stutter.
  // Native scrolling runs off the main thread; home.css scroll-behavior + scroll-padding-top glide in-page links.

  function initLenis() { /* no-op: smooth scrolling is native now (home.css) */ }

  /** app.js and home.js call these for programmatic scrolls: an eased native glide. */
  window.cheetiFx = {
    scrollTo(el, block = "start") {
      if (!el) return false;
      el.scrollIntoView({ behavior: "smooth", block });
      return true;
    },
    scrollToY(y) {
      window.scrollTo({ top: y, behavior: "smooth" });
      return true;
    },
  };

  // ---------------------------------------------------------------- landing reveals

  /** Section titles: each line rises out of its own mask. SplitText keeps the full text for screen readers. */
  function titleReveals() {
    $$("[data-reveal]").forEach((el) => {
      const split = Split.create(el, {
        type: "lines", mask: "lines", linesClass: "lp-rl", autoSplit: true,
        onSplit: (self) => g.from(self.lines, {
          yPercent: 110, duration: 0.9, stagger: 0.08, ease: EASE,
          scrollTrigger: { trigger: el, start: "top 88%", once: true },
        }),
      });
      splits.push(split);
    });
  }

  /** Cards in a [data-stagger] list fade up, 40 ms apart, in batches as they reach the viewport. */
  function cardReveals() {
    const items = $$("[data-stagger] > *");
    // Browsers with CSS scroll timelines get the genie entrance from home.css instead (off the main thread).
    if (!items.length || (window.CSS && CSS.supports("animation-timeline: view()"))) return;
    g.set(items, { y: 28, opacity: 0, transition: "none" });
    ST.batch(items, {
      start: "top 92%", once: true,
      onEnter: (batch) => g.to(batch, { y: 0, opacity: 1, duration: 0.8, ease: EASE, stagger: 0.04, clearProps: "transform,opacity,transition" }),
    });
  }

  function footerFill() {
    if (!$(".foot-fill")) return;
    // Telugu vowel signs rise above the text box: the final clip reaches past it.
    g.fromTo(".foot-fill", { clipPath: "inset(100% -5% -15% -5%)" }, {
      clipPath: "inset(-45% -5% -15% -5%)", ease: "none",
      scrollTrigger: { trigger: ".footer", start: "top bottom", end: "bottom 104%", scrub: true },
    });
  }

  /** Desktop: primary buttons and mics lean towards the pointer (CSS "translate", so press-scale still works). */
  function magnets() {
    if (!finePointer()) return;
    const SEL = "[data-magnetic], .lp-mic, .mic-btn, .mini-mic, .btn-solid, .btn-ink";
    const items = new Map();   // element -> { x, y, tx, ty }
    let current = null;
    const release = (el) => { const it = items.get(el); if (it) { it.tx = 0; it.ty = 0; } };
    document.addEventListener("pointermove", (e) => {
      if (e.pointerType && e.pointerType !== "mouse") return;
      const el = e.target instanceof Element ? e.target.closest(SEL) : null;
      if (current && current !== el) release(current);
      current = el;
      if (!el) return;
      const it = items.get(el) || { x: 0, y: 0, tx: 0, ty: 0 };
      items.set(el, it);
      const r = el.getBoundingClientRect();
      const round = el.matches(".lp-mic, .mic-btn");
      const k = round ? 0.22 : 0.16;
      const max = round ? 12 : 8;
      it.tx = clamp((e.clientX - (r.left - it.x + r.width / 2)) * k, -max, max);
      it.ty = clamp((e.clientY - (r.top - it.y + r.height / 2)) * k, -max, max);
    }, { passive: true });
    html.addEventListener("pointerleave", () => { if (current) release(current); current = null; });
    g.ticker.add(() => {
      items.forEach((it, el) => {
        it.x += (it.tx - it.x) * 0.18;
        it.y += (it.ty - it.y) * 0.18;
        if (Math.abs(it.x) < 0.05 && Math.abs(it.y) < 0.05 && !it.tx && !it.ty) {
          el.style.removeProperty("translate");
          items.delete(el);
          return;
        }
        el.style.translate = `${it.x.toFixed(2)}px ${it.y.toFixed(2)}px`;
      });
    });
  }

  // ---------------------------------------------------------------- genie (a saved listing flies into "My inventory")

  /** 12 stacked clones of `source`, each showing one horizontal band, in a fixed layer above the page. */
  function makeGenie(source) {
    const layer = document.createElement("div");
    layer.className = "genie-layer";
    layer.setAttribute("aria-hidden", "true");
    layer.style.visibility = "hidden";
    const strips = [];
    for (let i = 0; i < STRIPS; i += 1) {
      const strip = document.createElement("div");
      strip.className = "genie-strip";
      const clone = source.cloneNode(true);
      clone.removeAttribute("id");
      clone.querySelectorAll("[id]").forEach((el) => el.removeAttribute("id"));
      strip.appendChild(clone);
      layer.appendChild(strip);
      strips.push({ strip, clone });
    }
    document.body.appendChild(layer);
    return { layer, strips, sized: "" };
  }

  /** Size the strips for a source rectangle (only when the size changed). */
  function sizeGenie(genie, w, h) {
    const key = `${Math.round(w)}x${Math.round(h)}`;
    if (genie.sized === key) return;
    genie.sized = key;
    const band = h / STRIPS;
    genie.strips.forEach(({ strip, clone }, i) => {
      strip.style.width = `${w}px`;
      strip.style.height = `${band + 2.5}px`;   // overlap: no seams between strips
      clone.style.width = `${w}px`;
      clone.style.top = `${-i * band}px`;
    });
  }

  const smooth = (t) => t * t * (3 - 2 * t);
  const easeIn = (t) => t * t * t;

  /** Draw the genie at progress p (0 = the slip, 1 = gone into the target).
   *  The edge nearest the target races there first, the far edge follows, and the strips always tile the space
   *  between them (one continuous sheet). Each strip narrows and slides towards the target the closer it gets,
   *  skews to meet the strip below it, and is clipped to a trapezoid: together they form the funnel. */
  function drawGenie(genie, p, src, tgt) {
    sizeGenie(genie, src.width, src.height);
    const w = src.width;
    const band = src.height / STRIPS;
    const tx = tgt.left + tgt.width / 2;
    const ty = tgt.top + tgt.height / 2;
    const tw = Math.max(8, Math.min(tgt.width, tgt.height) * 0.5);
    const down = ty >= src.top + src.height / 2;
    const lead = easeIn(clamp(p / 0.6));
    const trail = easeIn(clamp((p - 0.3) / 0.7));
    const srcBottom = src.top + src.height;
    const top = down ? src.top + (ty - src.top) * trail : src.top + (ty - src.top) * lead;
    const bottom = down ? srcBottom + (ty - srcBottom) * lead : srcBottom + (ty - srcBottom) * trail;
    const h = Math.max(0, bottom - top) / STRIPS;
    const cx = src.left + w / 2;
    const rows = genie.strips.map((_, i) => {
      const y = top + i * h;
      const restMid = src.top + (i + 0.5) * band;
      const span = Math.abs(ty - restMid) || 1;
      const c = smooth(clamp(1 - Math.abs(ty - (y + h / 2)) / span));   // 0 at rest, 1 at the target
      return { y, x: cx + (tx - cx) * c, width: w + (tw - w) * c };
    });
    const fade = 1 - clamp((p - 0.9) / 0.1);
    genie.strips.forEach(({ strip }, i) => {
      const r = rows[i];
      const next = rows[i + 1] || r;
      const skew = h > 0.5 ? clamp(Math.atan2(next.x - r.x, h) * (180 / Math.PI), -60, 60) : 0;
      const pinch = clamp((1 - next.width / r.width) / 2, 0, 0.45) * 100;
      strip.style.transform = `translate3d(${(r.x - w / 2).toFixed(1)}px, ${r.y.toFixed(1)}px, 0) skewX(${skew.toFixed(2)}deg) scale(${(r.width / w).toFixed(4)}, ${(h / band).toFixed(4)})`;
      strip.style.clipPath = `polygon(0% 0%, 100% 0%, ${(100 - pinch).toFixed(2)}% 100%, ${pinch.toFixed(2)}% 100%)`;
      strip.style.opacity = String(fade);
    });
  }

  function gulp(el) {
    if (!el) return;
    g.fromTo(el, { scale: 1 }, { scale: 1.1, duration: 0.16, yoyo: true, repeat: 1, ease: "power2.out", clearProps: "scale" });
  }

  /** A saved listing lifts off the card as a small slip and genies into the "My inventory" tab. */
  function saveGenie(detail) {
    const from = $("#sec-listing .big-title") || $("#story");
    const tab = $("#tab-inventory");
    if (!from || !tab) return;
    const a = from.getBoundingClientRect();
    const mini = document.createElement("div");
    mini.className = "slip";
    mini.style.cssText = "position:absolute;width:260px;padding:20px 18px 14px";
    mini.innerHTML = `<div class="slip-head"><span lang="te">చీటీ</span><span></span></div>
      <div class="slip-foot" style="margin-top:10px"><span></span><b class="num"></b></div>`;
    mini.querySelector(".slip-head span:last-child").textContent = String(detail.id || "");
    mini.querySelector(".slip-foot span").textContent = detail.title || "";
    mini.querySelector(".slip-foot b").textContent = detail.amount || "";
    const genie = makeGenie(mini);
    const probe = genie.strips[0].clone;                // measure one clone's natural height
    probe.style.position = "absolute";
    const h = probe.offsetHeight || 120;
    // Lift off from the listing title, or from the nearest visible point when it is scrolled away.
    const top = clamp(a.top - 10, 90, window.innerHeight - h - 24);
    const src = { left: clamp(a.left, 16, window.innerWidth - 276), top, width: 260, height: h };
    genie.layer.style.visibility = "visible";
    const state = { p: 0 };
    drawGenie(genie, 0, src, tab.getBoundingClientRect());
    g.timeline({ onComplete: () => { genie.layer.remove(); gulp(tab); } })
      .fromTo(genie.layer, { opacity: 0 }, { opacity: 1, duration: 0.25 }, 0.5)
      .to(state, { p: 1, duration: 0.9, ease: "power2.in",
        onUpdate: () => drawGenie(genie, state.p, src, tab.getBoundingClientRect()) }, 0.85);
  }

  // ---------------------------------------------------------------- workspace micro-interactions

  /** "₹28,000" counts up from 0 (width fixed first: no layout shift). */
  function countUp(root) {
    $$("[data-count]", root).forEach((el) => {
      const to = Number(el.dataset.count);
      const text = el.textContent;
      el.removeAttribute("data-count");
      if (!(to > 0)) return;
      el.style.display = "inline-block";
      el.style.minWidth = `${Math.ceil(el.getBoundingClientRect().width)}px`;
      const n = { v: 0 };
      g.to(n, { v: to, duration: 0.9, ease: "power3.out",
        onUpdate: () => { el.textContent = `₹${Math.round(n.v).toLocaleString("en-IN")}`; },
        onComplete: () => { el.textContent = text; } });
    });
  }

  /** "13 messages · 7 listings": the numbers count up. */
  function countChips(root) {
    $$('[aria-label="Import summary"] span', root).forEach((chip, i) => {
      const m = /^(\d+)(.*)$/.exec(chip.textContent);
      if (!m) return;
      const n = { v: 0 };
      const to = Number(m[1]);
      chip.style.minWidth = `${Math.ceil(chip.getBoundingClientRect().width)}px`;
      g.to(n, { v: to, duration: 0.8, delay: i * 0.06, ease: "power2.out",
        onUpdate: () => { chip.textContent = `${Math.round(n.v)}${m[2]}`; } });
    });
  }

  /** Reposts of one flat: copies stack up beside the card, then merge into it and "Seen 3×" settles. */
  function mergeDuplicates(root) {
    $$(".inv-slip[data-seen]", root).forEach((slip, k) => {
      const seen = Number(slip.dataset.seen) || 1;
      if (seen < 2) return;
      const copies = Array.from({ length: Math.min(seen - 1, 2) }, (_, j) => {
        const c = document.createElement("span");
        c.className = "dup-slip";
        c.setAttribute("aria-hidden", "true");
        slip.appendChild(c);
        return { c, j };
      });
      const badge = $$("span", slip).find((s) => /^Seen \d/.test(s.textContent));
      const tl = g.timeline({ delay: 0.5 + k * 0.12, onComplete: () => copies.forEach(({ c }) => c.remove()) });
      copies.forEach(({ c, j }) => {
        const side = j % 2 ? -1 : 1;
        tl.fromTo(c, { x: 0, y: 0, rotate: 0, opacity: 0 },
          { x: side * (26 + j * 14), y: -12 - j * 10, rotate: side * (5 + j * 3), opacity: 1, duration: 0.4, ease: EASE }, j * 0.08);
      });
      tl.to(copies.map(({ c }) => c), { x: 0, y: 0, rotate: 0, duration: 0.45, ease: "power3.in", stagger: 0.05 }, 0.75)
        .to(copies.map(({ c }) => c), { opacity: 0, duration: 0.15 }, ">-0.05");
      if (badge) tl.fromTo(badge, { scale: 1.25 }, { scale: 1, duration: 0.5, ease: EASE, clearProps: "scale" }, ">-0.1");
    });
  }

  /** Today's brief: the bars move while it is being spoken. */
  let briefTween = null;
  function onBrief(event) {
    const bars = $$("#brief-wave i");
    if (briefTween) { briefTween.kill(); briefTween = null; }
    if (event.detail && event.detail.on) {
      briefTween = g.to(bars, { scaleY: () => g.utils.random(0.2, 1), duration: 0.18, ease: "sine.inOut",
        repeat: -1, yoyo: true, repeatRefresh: true, stagger: { each: 0.025, from: "center" } });
    } else {
      g.to(bars, { scaleY: 0.35, duration: 0.3 });
    }
  }

  let refreshTimer = 0;
  function refreshSoon() {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => ST.refresh(), 160);
  }

  /** The sliding pill sits in the selected tab; GSAP Flip moves it between tabs. */
  function moveTabPill(tab, animate) {
    const pill = $(".tab-ind");
    const button = $(`#tab-${tab}`);
    if (!pill || !button || pill.parentElement === button) return;
    const state = Flip.getState(pill);
    button.prepend(pill);
    if (animate) Flip.from(state, { duration: 0.45, ease: "power3.inOut", scale: true });
  }

  function onTab(event) {
    const tab = event.detail && event.detail.tab;
    moveTabPill(tab, true);
    const panel = $(`#panel-${tab}`);
    if (panel) g.fromTo(panel, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.4, ease: "power2.out", clearProps: "transform,opacity" });
    refreshSoon();
  }

  /** New content: the listing card wipes in top → bottom, then its chips rise in (50 ms apart). */
  function onRender(event) {
    const { root, fresh, inbox } = event.detail || {};
    refreshSoon();
    if (!fresh || !root) return;
    if (inbox) {
      countChips(root);
      if (some($$(".inv-slip", root))) g.from($$(".inv-slip", root), { opacity: 0, y: 24, duration: 0.55, stagger: 0.07, ease: EASE, clearProps: "opacity,y" });
      mergeDuplicates(root);
      return;
    }
    countUp(root);
    g.fromTo(root, { clipPath: "inset(-2% -2% 100% -2%)" }, { clipPath: "inset(-2% -2% -2% -2%)", duration: 0.8, ease: "power3.inOut", clearProps: "clipPath" });
    if (some($$(".chip", root))) g.from($$(".chip", root), { opacity: 0, scale: 0.94, y: 8, duration: 0.42, stagger: 0.05, delay: 0.35, ease: EASE, clearProps: "transform,opacity" });
    if (some($$(".match", root))) g.from($$(".match", root), { opacity: 0, y: 16, duration: 0.5, stagger: 0.08, delay: 0.55, ease: "power2.out", clearProps: "transform,opacity" });
  }

  function onVisibility() {
    if (document.hidden) { g.globalTimeline.pause(); if (lenis) lenis.stop(); }
    else { g.globalTimeline.resume(); if (lenis) lenis.start(); }
  }

  // ---------------------------------------------------------------- boot

  async function start() {
    const fonts = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
    await Promise.race([fonts, new Promise((done) => setTimeout(done, 1500))]);
    if (html.classList.contains("no-fx")) return;      // the 4 s safety timer already gave up
    try {
      ctx = g.context(() => {
        initLenis();
        titleReveals();
        cardReveals();
        footerFill();
        magnets();
      });
      html.classList.remove("fx-pending");
      html.classList.add("fx-ready");
      const selected = $('[role="tab"][aria-selected="true"]');
      if (selected) moveTabPill(selected.dataset.tab, false);
      document.addEventListener("cheeti:tab", onTab);
      document.addEventListener("cheeti:render", onRender);
      document.addEventListener("cheeti:saved", (e) => saveGenie(e.detail || {}));
      document.addEventListener("visibilitychange", onVisibility);
      document.addEventListener("cheeti:brief", onBrief);
      window.addEventListener("load", refreshSoon);
    } catch (err) {
      console.warn("[cheeti fx] error, switching motion off:", err);
      try { if (ctx) ctx.revert(); } catch (_) { /* already gone */ }
      splits.forEach((s) => { try { s.revert(); } catch (_) { /* reverted */ } });
      $$(".genie-layer").forEach((el) => el.remove());
      if (lenis) { try { lenis.destroy(); } catch (_) { /* gone */ } lenis = null; }
      noFx();
    }
  }

  start();
})();

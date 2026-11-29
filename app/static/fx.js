// Cheeti motion layer (optional): GSAP 3.13 (ScrollTrigger, SplitText, Flip) + Lenis, all from jsDelivr.
// Only transform, opacity and clip-path are animated. With reduced motion, a missing CDN or any error the page
// gets "no-fx": every element is shown in its final state and the app stays fully usable.
// app.js never depends on this file; it only emits events: cheeti:render, cheeti:tab, cheeti:saved, cheeti:listening.
(() => {
  "use strict";

  const html = document.documentElement;
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const clamp = (v, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, v));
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

  // ---------------------------------------------------------------- smooth scroll (Lenis)

  function initLenis() {
    if (typeof window.Lenis !== "function") return;
    lenis = new window.Lenis({ lerp: 0.11, smoothWheel: true });
    lenis.on("scroll", ST.update);
    g.ticker.add((time) => lenis.raf(time * 1000));
    g.ticker.lagSmoothing(0);
    // Plain in-page links (#how, #app, #why) glide; the skip link keeps its native jump + focus.
    document.addEventListener("click", (event) => {
      const link = event.target.closest('a[href^="#"]');
      if (!link || link.dataset.action || link.classList.contains("skip")) return;
      const target = document.getElementById(link.getAttribute("href").slice(1));
      if (!target) return;
      event.preventDefault();
      lenis.scrollTo(target, { offset: -72 });
    });
  }

  /** app.js calls this for every programmatic scroll. Returns false when Lenis is not running. */
  window.cheetiFx = {
    scrollTo(el, block = "start") {
      if (!lenis || !el) return false;
      const offset = block === "center" ? -(window.innerHeight / 2 - Math.min(el.offsetHeight, window.innerHeight) / 2) : -80;
      lenis.scrollTo(el, { offset });
      return true;
    },
  };

  // ---------------------------------------------------------------- small pieces

  function initGrain() {
    $$(".dark").forEach((section) => {
      const grain = document.createElement("span");
      grain.className = "grain";
      grain.setAttribute("aria-hidden", "true");
      section.prepend(grain);
      const tl = g.timeline({ repeat: -1 });
      [[-4, 3], [3, -5], [-2, 6], [5, -2], [0, 0]].forEach(([x, y], i) => tl.set(grain, { xPercent: x, yPercent: y }, i * 0.09));
    });
  }

  function initNav() {
    const nav = $("#nav");
    ST.create({ start: 40, end: "max", onToggle: (self) => nav.classList.toggle("is-small", self.isActive) });
  }

  /** Animate only when there is something to animate (keeps the console quiet). */
  const some = (list) => (list && list.length ? list : null);

  /** Split an element into words for animation (kept so an error can revert it). */
  function words(el) {
    const split = new Split(el, { type: "words", wordsClass: "word" });
    splits.push(split);
    return split.words;
  }

  function drawUnderline(line, delay = 0, trigger = null) {
    g.fromTo(line, { clipPath: "inset(0% 100% 0% 0%)" }, {
      clipPath: "inset(0% 0% 0% 0%)", duration: 0.9, ease: "power3.inOut", delay,
      scrollTrigger: trigger ? { trigger, start: "top 80%", once: true } : undefined,
    });
  }

  // ---------------------------------------------------------------- hero

  function heroIntro() {
    const heroWords = $$(".mega .line").flatMap(words);
    g.set(heroWords, { yPercent: 115, opacity: 0, rotate: 4 });
    html.classList.remove("fx-pending");
    const tl = g.timeline({ defaults: { ease: "expo.out" } });
    tl.from(".hero .kicker", { y: 14, opacity: 0, duration: 0.7 }, 0)
      .to(heroWords, { yPercent: 0, opacity: 1, rotate: 0, duration: 1.15, stagger: 0.075 }, 0.1)
      .from([".hero-sub", ".hero-cta"], { y: 18, opacity: 0, duration: 0.8, stagger: 0.1 }, 0.6)
      .fromTo(".hero-slip-wrap", { clipPath: "polygon(0% -10%, 0% -10%, 0% -10%)" },
        { clipPath: "polygon(0% -10%, 240% -10%, 0% 240%)", duration: 1.3, ease: "power3.inOut", clearProps: "clipPath" }, 0.35);
    drawUnderline(".hero .u-line", 1.05);
    return g.to("#hero-slip", { y: -10, duration: 2.6, ease: "sine.inOut", yoyo: true, repeat: -1, delay: 1.6 });
  }

  // ---------------------------------------------------------------- genie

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

  /** Where the slip goes: the big mic when it is on screen, else the "New listing" tab. */
  function micTarget() {
    const mic = $("#mic");
    const r = mic && mic.getBoundingClientRect();
    if (r && r.width) return r;
    return $("#tab-new").getBoundingClientRect();
  }

  function gulp(el) {
    if (!el) return;
    g.fromTo(el, { scale: 1 }, { scale: 1.12, duration: 0.16, yoyo: true, repeat: 1, ease: "power2.out", clearProps: "scale" });
  }

  /** Signature moment: scrolling from the hero to the app sucks the paper slip into the mic. */
  function heroGenie(floatTween) {
    const slip = $("#hero-slip");
    if (!slip) return;
    const genie = makeGenie(slip);
    const START = 0.1;                                  // first 10 %: the slip straightens and stops floating
    let landed = false;
    const render = (p) => {
      if (p <= 0.001) {
        floatTween.play();
        g.set(slip, { opacity: 1, rotate: 2.5 });
        genie.layer.style.visibility = "hidden";
        return;
      }
      floatTween.pause();
      if (p < START) {
        g.set(slip, { opacity: 1, y: 0, rotate: 2.5 * (1 - p / START) });   // the 2.5deg tilt straightens out
        genie.layer.style.visibility = "hidden";
        return;
      }
      g.set(slip, { opacity: 0, y: 0, rotate: 0 });
      const q = (p - START) / (1 - START);
      genie.layer.style.visibility = q >= 1 ? "hidden" : "visible";
      const box = slip.getBoundingClientRect();         // unrotated now: its real box
      drawGenie(genie, q, box, micTarget());
      if (q >= 0.98 && !landed) { landed = true; gulp($("#mic")); }
      if (q < 0.9) landed = false;
    };
    ST.create({
      trigger: "#top", start: "top top", endTrigger: "#app", end: "top 15%",
      onUpdate: (self) => render(self.progress),
      onRefresh: (self) => render(self.progress),
    });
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
    mini.innerHTML = `<div class="slip-head"><span lang="te">చీటీ</span><span>${String(detail.id || "")}</span></div>
      <div class="slip-foot" style="margin-top:10px"><span></span><b class="num"></b></div>`;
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
      .to(state, { p: 1, duration: 1.05, ease: "power2.in",
        onUpdate: () => drawGenie(genie, state.p, src, tab.getBoundingClientRect()) }, 0.95);
  }

  // ---------------------------------------------------------------- the workspace grows out of the mic

  function circleReveal() {
    const mm = g.matchMedia();
    mm.add("(min-width: 768px)", () => {
      const app = $("#app");
      const centre = () => {
        const box = app.getBoundingClientRect();
        const m = micTarget();
        const x = m.left + m.width / 2 - box.left;
        const y = m.top + m.height / 2 - box.top;
        return { x, y, r: Math.hypot(Math.max(x, box.width - x), Math.max(y, box.height - y)) + 40 };
      };
      g.fromTo(app, { clipPath: () => { const c = centre(); return `circle(80px at ${c.x}px ${c.y}px)`; } }, {
        clipPath: () => { const c = centre(); return `circle(${c.r}px at ${c.x}px ${c.y}px)`; },
        ease: "power1.in",
        scrollTrigger: {
          trigger: app, start: "top bottom", end: "top 15%", scrub: true, invalidateOnRefresh: true,
          onLeave: () => g.set(app, { clipPath: "none" }),      // later growth (new results) is never clipped
        },
      });
    });
  }

  // ---------------------------------------------------------------- clip-path reveals, marquee, how, why, footer

  /** Headlines rise line by line from inset(100% 0 0 0) to inset(0); the split is undone afterwards. */
  function lineReveals() {
    $$(".promise, .sec-title").forEach((el) => {
      const split = new Split(el, { type: "lines", linesClass: "rl" });
      splits.push(split);
      const unders = $$(".u-line", el);
      if (unders.length) g.set(unders, { clipPath: "inset(0% 100% 0% 0%)" });
      g.fromTo(split.lines, { clipPath: "inset(100% 0% -30% 0%)", yPercent: 40 }, {
        clipPath: "inset(0% 0% -30% 0%)", yPercent: 0, duration: 1, stagger: 0.12, ease: "expo.out",
        scrollTrigger: { trigger: el, start: "top 85%", once: true },
        onComplete: () => { split.revert(); $$(".u-line", el).forEach((line) => drawUnderline(line)); },
      });
    });
    // Illustrations get a diagonal wipe.
    $$(".ghost").forEach((el) => {
      g.fromTo(el, { clipPath: "polygon(0% 0%, 0% 0%, 0% 0%)" }, {
        clipPath: "polygon(0% 0%, 240% 0%, 0% 240%)", duration: 1.2, ease: "power3.inOut", clearProps: "clipPath",
        scrollTrigger: { trigger: el, start: "top 85%", once: true },
      });
    });
  }

  /** Two opposite bands; scrolling faster spins them faster. */
  function marquees() {
    const a = g.to(".m-a .marquee-track", { xPercent: -50, ease: "none", duration: 30, repeat: -1 });
    const b = g.fromTo(".m-b .marquee-track", { xPercent: -50 }, { xPercent: 0, ease: "none", duration: 38, repeat: -1 });
    let target = 1;
    let speed = 1;
    ST.create({ start: 0, end: "max", onUpdate: (self) => { target = 1 + Math.min(Math.abs(self.getVelocity()) / 320, 6); } });
    g.ticker.add(() => {
      speed += (target - speed) * 0.12;
      target += (1 - target) * 0.06;
      a.timeScale(speed);
      b.timeScale(speed);
    });
  }

  /** Desktop: the 5 panels slide sideways while the section is pinned. Phones keep the swipeable row. */
  function howItWorks() {
    const mm = g.matchMedia();
    mm.add("(min-width: 1024px)", () => {
      const section = $("#how");
      const track = $(".how-track");
      section.classList.add("how-pin");
      const distance = () => Math.max(0, track.scrollWidth - document.documentElement.clientWidth);
      g.to(track, {
        x: () => -distance(), ease: "none",
        scrollTrigger: { trigger: section, start: "top top", end: () => `+=${distance()}`, pin: true, scrub: 0.6, invalidateOnRefresh: true },
      });
      return () => section.classList.remove("how-pin");
    });
    $$(".how-no").forEach((n) => g.from(n, { yPercent: 60, opacity: 0, duration: 0.8, ease: "expo.out",
      scrollTrigger: { trigger: "#how", start: "top 70%", once: true } }));
  }

  /** Three giant lines, revealed word by word as they scroll in. */
  function whyLines() {
    $$(".why-big").forEach((el) => {
      g.fromTo(words(el), { opacity: 0.12 }, { opacity: 1, stagger: 0.1, ease: "none",
        scrollTrigger: { trigger: el, start: "top 88%", end: "top 45%", scrub: true } });
    });
    $$(".why-sub").forEach((el) => g.from(el, { opacity: 0, y: 16, duration: 0.8, ease: "power2.out",
      scrollTrigger: { trigger: el, start: "top 90%", once: true } }));
  }

  function footerFill() {
    // Telugu vowel signs rise above the text box: the final clip reaches past it.
    g.fromTo(".foot-fill", { clipPath: "inset(100% -5% -15% -5%)" }, {
      clipPath: "inset(-45% -5% -15% -5%)", ease: "none",
      scrollTrigger: { trigger: ".footer", start: "top bottom", end: "bottom 104%", scrub: true },
    });
  }

  // ---------------------------------------------------------------- Phase 3: hero lines, cursor, magnets

  const finePointer = () => window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  /** The vertical lines behind the hero: a slow breathing wave; near the cursor they swell and the field drifts. */
  function heroLines() {
    const field = $(".hero-lines");
    const hero = $("#top");
    if (!field || !hero) return;
    const bars = $$("i", field);
    const n = bars.length;
    let target = 0.5;
    let at = 0.5;
    let want = 0;
    let near = 0;
    let visible = true;
    let time = 0;
    hero.addEventListener("pointermove", (e) => {
      const r = hero.getBoundingClientRect();
      target = clamp((e.clientX - r.left) / r.width);
      want = 1;
    });
    hero.addEventListener("pointerleave", () => { want = 0; });
    ST.create({ trigger: hero, start: "top bottom", end: "bottom top", onToggle: (self) => { visible = self.isActive; } });
    g.from(bars, { scaleY: 0, duration: 1.1, ease: "expo.out", stagger: { each: 0.012, from: "center" } });
    g.delayedCall(1.2, () => g.ticker.add((_, delta) => {
      if (!visible) return;
      time += delta / 1000;
      at += (target - at) * 0.08;
      near += (want - near) * 0.06;
      for (let i = 0; i < n; i += 1) {
        const pos = i / (n - 1);
        const bump = Math.exp(-((pos - at) ** 2) / 0.008) * near;
        const base = 0.42 + 0.18 * Math.sin(time * 1.5 + i * 0.32);
        bars[i].style.transform = `scaleY(${(base + bump * 0.6).toFixed(3)})`;
        bars[i].style.opacity = (0.22 + bump * 0.5).toFixed(3);
      }
      field.style.transform = `translate3d(${((at - 0.5) * -46 * near).toFixed(1)}px, 0, 0)`;
    }));
  }

  /** Desktop: a tomato dot plus a lagging ring; over any mic the ring fills and says "Speak". */
  function cursor() {
    if (!finePointer()) return;
    const dot = document.createElement("div");
    const ring = document.createElement("div");
    dot.className = "cur-dot";
    ring.className = "cur-ring";
    [dot, ring].forEach((el) => { el.setAttribute("aria-hidden", "true"); document.body.appendChild(el); });
    html.classList.add("has-cursor");
    const dx = g.quickTo(dot, "x", { duration: 0.08 });
    const dy = g.quickTo(dot, "y", { duration: 0.08 });
    const rx = g.quickTo(ring, "x", { duration: 0.45, ease: "power3" });
    const ry = g.quickTo(ring, "y", { duration: 0.45, ease: "power3" });
    const MIC = "#mic, #bar-mic, #hero-mic, #ask-mic, #update-mic, #say-fix";
    const LINK = "a, button, label, summary, select, [role='tab']";
    let mode = "";
    document.addEventListener("pointermove", (e) => {
      if (e.pointerType && e.pointerType !== "mouse") return;
      dx(e.clientX); dy(e.clientY); rx(e.clientX); ry(e.clientY);
      const el = e.target instanceof Element ? e.target : null;
      const next = el && el.closest(MIC) ? "mic" : (el && el.closest(LINK) ? "link" : "");
      ring.classList.toggle("on-dark", Boolean(el && el.closest(".dark, .card-dark, .nav")));
      if (next !== mode) {
        mode = next;
        ring.classList.toggle("is-mic", mode === "mic");
        ring.classList.toggle("is-link", mode === "link");
        ring.textContent = mode === "mic" ? "Speak" : "";
        g.to(ring, { scale: mode === "mic" ? 1.9 : (mode === "link" ? 1.35 : 1), duration: 0.3, ease: "power3.out" });
      }
      g.to([dot, ring], { opacity: 1, duration: 0.2, overwrite: "auto" });
    }, { passive: true });
    document.documentElement.addEventListener("pointerleave", () => g.to([dot, ring], { opacity: 0, duration: 0.2 }));
  }

  /** Desktop: primary buttons and mics lean towards the pointer (CSS "translate", so press-scale still works). */
  function magnets() {
    if (!finePointer()) return;
    const SEL = ".btn-solid, .btn-ink, .hero-mic, .mic-btn, .mini-mic, .help-btn";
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
      const k = el.matches(".hero-mic, .mic-btn") ? 0.22 : 0.16;
      const max = el.matches(".mic-btn") ? 12 : 8;
      it.tx = clamp((e.clientX - (r.left - it.x + r.width / 2)) * k, -max, max);
      it.ty = clamp((e.clientY - (r.top - it.y + r.height / 2)) * k, -max, max);
    }, { passive: true });
    document.documentElement.addEventListener("pointerleave", () => { if (current) release(current); current = null; });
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

  // ---------------------------------------------------------------- Phase 3: micro-interactions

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

  /** Reposts of one flat: copies stack up beside the card, then merge into it and "Seen 3×" pops. */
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
          { x: side * (26 + j * 14), y: -12 - j * 10, rotate: side * (5 + j * 3), opacity: 1, duration: 0.4, ease: "back.out(1.6)" }, j * 0.08);
      });
      tl.to(copies.map(({ c }) => c), { x: 0, y: 0, rotate: 0, duration: 0.45, ease: "power3.in", stagger: 0.05 }, 0.75)
        .to(copies.map(({ c }) => c), { opacity: 0, duration: 0.15 }, ">-0.05");
      if (badge) tl.fromTo(badge, { scale: 1.35 }, { scale: 1, duration: 0.5, ease: "elastic.out(1, 0.5)", clearProps: "scale" }, ">-0.1");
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

  /** Round 3 cards rise in one after another (clip-path from the bottom up, then the dashed tag fades in). */
  function nextCards() {
    const cards = $$(".next-card");
    if (!cards.length) return;
    g.fromTo(cards, { clipPath: "inset(100% 0% 0% 0%)", y: 40 }, {
      clipPath: "inset(-4% -4% -4% -4%)", y: 0, duration: 1, stagger: 0.12, ease: "expo.out", clearProps: "clipPath",
      scrollTrigger: { trigger: ".next-grid", start: "top 85%", once: true },
    });
    g.from($$(".next-tag"), { opacity: 0, y: 6, duration: 0.5, stagger: 0.12, delay: 0.35,
      scrollTrigger: { trigger: ".next-grid", start: "top 85%", once: true } });
  }

  /** The honest number: 74 counts up, the big figure wipes up, bars grow from zero, cards rise in. */
  function honestNumber() {
    const section = $("#accuracy");
    if (!section) return;
    const big = $(".honest-big", section);
    const num = $("[data-n]", big);
    const to = Number(num.dataset.n) || 0;
    const st = { trigger: section, start: "top 70%", once: true };
    num.style.display = "inline-block";
    num.style.minWidth = `${Math.ceil(num.getBoundingClientRect().width)}px`;
    const n = { v: 0 };
    g.fromTo(big, { clipPath: "inset(100% 0% -10% 0%)" }, { clipPath: "inset(-10% 0% -10% 0%)", duration: 1, ease: "expo.out", clearProps: "clipPath", scrollTrigger: st });
    g.to(n, { v: to, duration: 1.4, ease: "power3.out", scrollTrigger: st,
      onStart: () => { num.textContent = "0"; },
      onUpdate: () => { num.textContent = String(Math.round(n.v)); },
      onComplete: () => { num.style.removeProperty("min-width"); num.style.removeProperty("display"); } });
    const bars = $$(".acc-bar", section);
    if (bars.length) g.from(bars, { scaleX: 0, duration: 1.1, ease: "expo.out", stagger: 0.06,
      scrollTrigger: { trigger: ".acc-chart", start: "top 75%", once: true } });
    const cards = $$(".honest-card, .honest-own", section);
    if (cards.length) g.fromTo(cards, { clipPath: "inset(100% 0% 0% 0%)", y: 30 }, {
      clipPath: "inset(-4% -4% -4% -4%)", y: 0, duration: 0.9, stagger: 0.1, ease: "expo.out", clearProps: "clipPath",
      scrollTrigger: { trigger: ".honest-cards", start: "top 85%", once: true } });
  }

  // ---------------------------------------------------------------- app events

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

  /** New content: the listing card wipes in top → bottom, then its chips pop in (50 ms apart). */
  function onRender(event) {
    const { root, fresh, inbox } = event.detail || {};
    refreshSoon();
    if (!fresh || !root) return;
    if (inbox) {
      countChips(root);
      if (some($$(".inv-slip", root))) g.from($$(".inv-slip", root), { opacity: 0, y: 24, duration: 0.55, stagger: 0.07, ease: "back.out(1.4)", clearProps: "opacity,y" });
      mergeDuplicates(root);
      return;
    }
    countUp(root);
    g.fromTo(root, { clipPath: "inset(-2% -2% 100% -2%)" }, { clipPath: "inset(-2% -2% -2% -2%)", duration: 0.8, ease: "power3.inOut", clearProps: "clipPath" });
    if (some($$(".chip", root))) g.from($$(".chip", root), { opacity: 0, scale: 0.9, y: 8, duration: 0.42, stagger: 0.05, delay: 0.35, ease: "back.out(1.7)", clearProps: "transform,opacity" });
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
        initGrain();
        initNav();
        const float = heroIntro();
        heroGenie(float);
        circleReveal();
        lineReveals();
        marquees();
        howItWorks();
        whyLines();
        footerFill();
        heroLines();
        nextCards();
        honestNumber();
        cursor();
        magnets();
      });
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
      $$(".genie-layer, .grain").forEach((el) => el.remove());
      if (lenis) { try { lenis.destroy(); } catch (_) { /* gone */ } lenis = null; }
      noFx();
    }
  }

  start();
})();

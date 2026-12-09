// Share card image (ported from the classic page): a 1080×1080 PNG drawn on <canvas>.
// Only listing facts: never the owner's name or any phone number.

import { choiceLabel, display, inr, money, shortDate, toast } from "./ui.js";

const CARD_PX = 1080;
const CARD_FIELDS = ["area_sqft", "floor", "furnishing", "parking", "tenant", "facing", "available_from", "deposit"];
const CARD_INK = "#16130F";
const CARD_CREAM = "#F3EDE3";
const CARD_PAPER = "#FFFDF8";
const CARD_TOMATO = "#FF4A1C";
const CARD_SAFFRON = "#FFB21E";
const CARD_DISPLAY = '"Bricolage Grotesque", "Arial Black", Impact, sans-serif';
const CARD_SANS = '"Geist", "Segoe UI", Roboto, Arial, sans-serif';

/** Up to 5 short chips: "1,200 sq ft", "3rd floor", "Semi-furnished", ... */
function cardChips(L) {
  return CARD_FIELDS.map((f) => {
    if (f === "available_from" && L.available_from) return `From ${shortDate(L.available_from)}`;
    if (f === "deposit" && L.deposit) return `Deposit ₹${money(L.deposit)}`;
    return display(f, L[f]);
  }).filter(Boolean).slice(0, 5);
}

function cardText(L) {
  const sale = L.deal === "sale";
  const amount = sale ? L.price : L.rent;
  const type = (L.property_type || "flat") === "flat" ? "Flat" : choiceLabel("property_type", L.property_type);
  return {
    deal: sale ? "FOR SALE" : "FOR RENT",
    what: L.bhk ? `${L.bhk}BHK` : type,
    place: L.locality || "Hyderabad",
    amount: amount ? `₹${sale ? money(amount) : inr(amount)}` : (sale ? "Price on request" : "Rent on request"),
    per: !sale && amount ? "/month" : "",
  };
}

function fitFont(ctx, text, maxWidth, size, family, min = 48) {
  let s = size;
  ctx.font = `800 ${s}px ${family}`;
  while (s > min && ctx.measureText(text).width > maxWidth) {
    s -= 4;
    ctx.font = `800 ${s}px ${family}`;
  }
  return s;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function drawLogo(ctx, x, y, scale) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(scale, scale);
  ctx.lineWidth = 2;
  ctx.lineJoin = "round";
  ctx.strokeStyle = CARD_INK;
  const slip = new Path2D("M7 3h18v24l-3-2-3 2-3-2-3 2-3-2-3 2z");
  ctx.fillStyle = CARD_PAPER;
  ctx.fill(slip);
  ctx.stroke(slip);
  ctx.lineCap = "round";
  ctx.stroke(new Path2D("M11 10h10M11 14h10M11 18h6"));
  ctx.fillStyle = CARD_TOMATO;
  ctx.beginPath();
  ctx.arc(22, 21, 4, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function drawChips(ctx, chips, left, top, maxRight) {
  const h = 62;
  let x = left;
  let y = top;
  ctx.font = `700 32px ${CARD_SANS}`;
  ctx.textBaseline = "middle";
  for (const text of chips) {
    const w = ctx.measureText(text).width + 52;
    if (x + w > maxRight) {
      x = left;
      y += h + 14;
      if (y > top + h + 14) break;   // two rows at most
    }
    roundRect(ctx, x, y, w, h, h / 2);
    ctx.fillStyle = CARD_CREAM;
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = CARD_INK;
    ctx.stroke();
    ctx.fillStyle = CARD_INK;
    ctx.fillText(text, x + 26, y + h / 2 + 2);
    x += w + 14;
  }
  ctx.textBaseline = "alphabetic";
}

/** Draw the card on a new canvas. */
export async function drawShareCard(L) {
  try {
    await Promise.all([document.fonts.load(`800 200px ${CARD_DISPLAY}`), document.fonts.load(`700 32px ${CARD_SANS}`)]);
  } catch (_) { /* fallback fonts are fine */ }
  const canvas = document.createElement("canvas");
  canvas.width = CARD_PX;
  canvas.height = CARD_PX;
  const ctx = canvas.getContext("2d");
  const t = cardText(L);
  const left = 120;
  const width = 840;

  ctx.fillStyle = CARD_CREAM;
  ctx.fillRect(0, 0, CARD_PX, CARD_PX);
  roundRect(ctx, 78, 78, 944, 944, 44);          // offset shadow
  ctx.fillStyle = CARD_INK;
  ctx.fill();
  roundRect(ctx, 60, 60, 944, 944, 44);          // the card
  ctx.fillStyle = CARD_PAPER;
  ctx.fill();
  ctx.save();
  ctx.clip();
  ctx.fillStyle = CARD_INK;                       // bottom strip
  ctx.fillRect(60, 900, 944, 110);
  ctx.restore();
  roundRect(ctx, 60, 60, 944, 944, 44);
  ctx.lineWidth = 8;
  ctx.strokeStyle = CARD_INK;
  ctx.stroke();

  ctx.font = `700 34px ${CARD_SANS}`;
  const pillW = ctx.measureText(t.deal).width + 56;
  roundRect(ctx, left, 120, pillW, 64, 32);
  ctx.fillStyle = CARD_INK;
  ctx.fill();
  ctx.fillStyle = CARD_CREAM;
  ctx.textBaseline = "middle";
  ctx.fillText(t.deal, left + 28, 154);
  ctx.textBaseline = "alphabetic";
  drawLogo(ctx, 856, 108, 3.4);

  fitFont(ctx, t.what.toUpperCase(), width, 230, CARD_DISPLAY);
  ctx.fillStyle = CARD_INK;
  ctx.fillText(t.what.toUpperCase(), left, 430);
  fitFont(ctx, t.place.toUpperCase(), width, 150, CARD_DISPLAY);
  ctx.fillStyle = CARD_TOMATO;
  ctx.fillText(t.place.toUpperCase(), left, 580);
  ctx.font = `700 40px ${CARD_SANS}`;
  const perW = t.per ? ctx.measureText(t.per).width + 16 : 0;
  fitFont(ctx, t.amount, width - perW, 130, CARD_DISPLAY);
  ctx.fillStyle = CARD_INK;
  ctx.fillText(t.amount, left, 730);
  if (t.per) {
    const amountW = ctx.measureText(t.amount).width;
    ctx.font = `700 40px ${CARD_SANS}`;
    ctx.fillStyle = "#55483F";
    ctx.fillText(t.per, left + amountW + 16, 730);
  }

  drawChips(ctx, cardChips(L), left, 762, left + width);

  ctx.font = `700 36px ${CARD_SANS}`;
  ctx.fillStyle = CARD_CREAM;
  ctx.fillText("Listed by voice on Cheeti", left, 968);
  ctx.font = `800 56px ${CARD_DISPLAY}`;
  ctx.fillStyle = CARD_SAFFRON;
  ctx.textAlign = "right";
  ctx.fillText("Cheeti", left + width, 974);
  ctx.textAlign = "left";
  return canvas;
}

function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

/** Share card: phones share the PNG (when the browser can), everything else downloads it. */
export async function shareCard(L) {
  if (!L) { toast("Open the listing first"); return; }
  let blob = null;
  try {
    const canvas = await drawShareCard(L);
    blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
  } catch (_) {
    blob = null;
  }
  if (!blob) { toast("Couldn't draw the share card. Try again."); return; }
  const name = `cheeti-${String(L.id || "listing").toLowerCase()}.png`;
  const t = cardText(L);
  if (window.matchMedia("(pointer: coarse)").matches && navigator.canShare && typeof File === "function") {
    const file = new File([blob], name, { type: "image/png" });
    if (navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: `${t.what} ${t.deal.toLowerCase()} · ${t.place}` });
        return;
      } catch (err) {
        if (err && err.name === "AbortError") return;   // the broker closed the share sheet
      }
    }
  }
  downloadBlob(blob, name);
  toast("Share card saved");
}

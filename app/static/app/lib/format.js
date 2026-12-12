// One copy of the small formatters several pages used to repeat (F14).

import { inr } from "../ui.js";

/** Indian mobile: 10 digits starting 6-9. */
export const MOBILE = /^[6-9]\d{9}$/;

/** "Ravi Realty (demo)" -> "Ravi Realty" (fallback when empty). */
export const plainName = (name, fallback = "") =>
  String(name || fallback).replace(/\s*\((sample|demo)\)/i, "").trim();

/** Whole rupees: 28000 -> "₹28,000". */
export const rupees = (n) => `₹${inr(Math.round(Number(n) || 0))}`;

/** Paise (integers): 1350050 -> "₹13,500.50"; whole rupees drop the paise. */
export function paise(n) {
  const v = Math.round(Number(n) || 0);
  const r = Math.floor(Math.abs(v) / 100);
  const p = Math.abs(v) % 100;
  return `${v < 0 ? "-" : ""}₹${inr(r)}${p ? `.${String(p).padStart(2, "0")}` : ""}`;
}

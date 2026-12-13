// Save a file the page made (a Blob) with a real filename: Chrome laptop and Chrome Android.
// A hidden <a download> in the page is clicked; the blob URL lives 60 s, because Android hands
// the blob to its download manager after the click and an early revoke loses the file.

const KEEP_MS = 60000;

/** A blob: URL for `blob` that is revoked after a minute. */
export function blobUrl(blob) {
  const url = URL.createObjectURL(blob);
  setTimeout(() => URL.revokeObjectURL(url), KEEP_MS);
  return url;
}

/** Download `blob` as `filename` now. */
export function saveBlob(blob, filename) {
  const link = document.createElement("a");
  link.href = blobUrl(blob);
  link.download = filename;
  link.rel = "noopener";
  link.hidden = true;
  document.body.appendChild(link);
  link.click();
  setTimeout(() => link.remove(), KEEP_MS);
}

/** "cheeti-my-data-YYYY-MM-DD.json" for today (local date). */
export function exportName(today = new Date()) {
  const pad = (n) => String(n).padStart(2, "0");
  return `cheeti-my-data-${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}.json`;
}

/** Hand `blob` to the person: <a download> first, then the share sheet with the file, then a
 *  new tab. Returns "saved" | "shared" | "opened" | "cancelled" | "failed". */
export async function deliverFile(blob, filename) {
  if ("download" in HTMLAnchorElement.prototype) {
    try { saveBlob(blob, filename); return "saved"; } catch (_) { /* next way */ }
  }
  try {
    const file = new File([blob], filename, { type: blob.type || "application/json" });
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      await navigator.share({ files: [file], title: filename });
      return "shared";
    }
  } catch (err) {
    if (err && err.name === "AbortError") return "cancelled";
  }
  try {
    if (window.open(blobUrl(blob), "_blank")) return "opened";   // "noopener" would always return null
  } catch (_) { /* nothing else to try */ }
  return "failed";
}

/** True while the tap that started this still counts as a user gesture (Chrome: ~5 s).
 *  Without one, Chrome may block a download it didn't see the person ask for. */
export function tapStillFresh() {
  const ua = navigator.userActivation;
  return !ua || ua.isActive;
}

/** The filename in Content-Disposition, else `fallback`. */
export function fileNameOf(res, fallback) {
  const cd = (res.headers && res.headers.get("Content-Disposition")) || "";
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  return m ? decodeURIComponent(m[1]).replace(/[\\/]/g, "_") : fallback;
}

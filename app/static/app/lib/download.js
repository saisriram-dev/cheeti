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

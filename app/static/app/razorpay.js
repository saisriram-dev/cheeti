// Razorpay Standard Checkout (F09D). checkout.js is the one outside script Cheeti loads, and only
// here, when someone presses Pay. The browser never sees the key secret: the server made the order
// and checks the signature (POST /api/payments/razorpay/confirm) before anything is marked paid.

const CHECKOUT_JS = "https://checkout.razorpay.com/v1/checkout.js";
let loading = null;

function loadCheckout() {
  if (window.Razorpay) return Promise.resolve();
  if (loading) return loading;
  loading = new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = CHECKOUT_JS;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => { loading = null; reject(new Error("load")); };
    document.head.appendChild(s);
  });
  return loading;
}

/** Open Checkout for `o` (from the server: order_id, key_id, amount, currency, name, description).
 *  Resolves {ok:true, data} | {ok:false, cancelled:true} | {ok:false, message}. */
export async function payWithRazorpay(o) {
  try { await loadCheckout(); } catch (_) {
    return { ok: false, message: "Couldn't load Razorpay. Check the internet and try again." };
  }
  return new Promise((resolve) => {
    let settled = false;
    const finish = (out) => { if (!settled) { settled = true; resolve(out); } };
    const rzp = new window.Razorpay({
      key: o.key_id, amount: o.amount, currency: o.currency || "INR", name: o.name || "Cheeti",
      description: o.description || "", order_id: o.order_id,
      theme: { color: getComputedStyle(document.documentElement).getPropertyValue("--saffron").trim() || "#F26B1D" },
      handler: async (r) => {
        try {
          const res = await fetch("/api/payments/razorpay/confirm", {
            method: "POST", credentials: "same-origin",
            headers: { "Content-Type": "application/json", "Idempotency-Key": `rzp-${r.razorpay_payment_id}` },
            body: JSON.stringify({ razorpay_order_id: r.razorpay_order_id, razorpay_payment_id: r.razorpay_payment_id,
              razorpay_signature: r.razorpay_signature }),
          });
          const data = await res.json().catch(() => ({}));
          finish(res.ok ? { ok: true, data } : { ok: false, message: data.error || "Payment not verified." });
        } catch (_) {
          finish({ ok: false, message: "Paid, but we couldn't confirm it yet. It will update by itself in a minute." });
        }
      },
      modal: { ondismiss: () => finish({ ok: false, cancelled: true, message: "Payment cancelled. Nothing was charged." }) },
    });
    rzp.on("payment.failed", (r) => {
      const why = r && r.error && r.error.description;
      finish({ ok: false, message: `Payment failed${why ? `: ${why}` : ""}. Nothing was charged. Try again.` });
    });
    rzp.open();
  });
}

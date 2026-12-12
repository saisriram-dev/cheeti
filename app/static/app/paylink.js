// The public SafeSplit pay link (/pay/<token>): the tenant or owner pays from their own phone.
(async () => {
  const btn = document.querySelector("[data-pay-token]");
  const msg = document.querySelector(".msg");
  if (!btn) return;
  const { payWithRazorpay } = await import("/static/app/razorpay.js");
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    msg.textContent = "Opening Razorpay…";
    try {
      const res = await fetch(`/pay/${encodeURIComponent(btn.dataset.payToken)}/order`, { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) { msg.textContent = data.error || "Couldn't start the payment."; btn.disabled = false; return; }
      msg.textContent = "";
      const out = await payWithRazorpay(data.razorpay);
      if (out.ok) { msg.textContent = "Paid. Thank you."; setTimeout(() => location.reload(), 900); return; }
      msg.textContent = out.message;
      btn.textContent = "Retry payment";
    } catch (_) {
      msg.textContent = "Network problem. Try again.";
    }
    btn.disabled = false;
  });
})();

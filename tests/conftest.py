"""Shared test setup: never touch the real database (/data/cheeti.db).

Test files that need their own DB still set CHEETI_DB per test; this is the fallback for
the ones that don't (it runs before any test module is imported).
"""

import os
import tempfile

os.environ.setdefault("CHEETI_DB", os.path.join(tempfile.mkdtemp(prefix="cheeti-tests-"), "cheeti.db"))

# Tests run offline: real Razorpay keys from .env (passed into the container) must never make
# a test call Razorpay. Tests that need keys set fake ones and mock HTTP (tests/test_payments.py).
for _name in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
    os.environ.pop(_name, None)


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_gemini_cache():
    """Gemini answers are cached in memory (app/llm.py); each test starts with none."""
    from app import llm
    llm.clear_cache()
    yield
    llm.clear_cache()

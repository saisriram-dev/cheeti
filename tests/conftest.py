"""Shared test setup: never touch the real database (/data/cheeti.db).

Test files that need their own DB still set CHEETI_DB per test; this is the fallback for
the ones that don't (it runs before any test module is imported).
"""

import os
import tempfile

os.environ.setdefault("CHEETI_DB", os.path.join(tempfile.mkdtemp(prefix="cheeti-tests-"), "cheeti.db"))

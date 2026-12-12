"""Names as people say them: labels like "(sample)" / "(demo)" off, first name only."""

from __future__ import annotations

import re

LABEL_RE = re.compile(r"\s*\((?:sample|demo)\)")


def plain(name: str | None) -> str:
    """'Ravi Realty (demo)' -> 'Ravi Realty'."""
    return LABEL_RE.sub("", name or "").strip()


def first_name(name: str | None) -> str | None:
    """'Priya Reddy (sample)' -> 'Priya' (anything in brackets dropped)."""
    if not name:
        return None
    clean = re.sub(r"\(.*?\)", "", name).strip()
    return clean.split()[0] if clean else None

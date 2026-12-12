"""One base class for the friendly errors every module raises (message + HTTP status)."""

from __future__ import annotations


class CheetiError(Exception):
    """A message that is safe to show, the HTTP status for the API, and optional `extra`
    for the JSON error body (a question to answer, what to do next)."""

    def __init__(self, message: str, status: int = 400, extra: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra or {}

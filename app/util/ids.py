"""Readable ids (L009, D004, N003, S002, CK001, INV-2026-0001, A001, DS001, T001, B103).

The next id is read inside the caller's write transaction (store.connect = BEGIN IMMEDIATE),
so two requests can't read the same number; the PRIMARY KEY / UNIQUE index catches anything
else, and insert_new() tries once more with a fresh id.
"""

from __future__ import annotations

import sqlite3
from typing import Callable


def next_id(conn: sqlite3.Connection, table: str, prefix: str, width: int = 3, floor: int = 0,
            column: str = "id", extra_sql: str = "") -> str:
    """prefix + (largest number after prefix, at least floor) + 1, zero-padded to width.

    Ids with other prefixes or non-digit tails (CB01, LB01) are ignored. extra_sql may add
    more ids with a UNION (e.g. ids the append-only ledger still remembers).
    """
    sql = f"SELECT {column} FROM {table} WHERE {column} LIKE ?" + (f" UNION {extra_sql}" if extra_sql else "")
    numbers = [int(row[0][len(prefix):]) for row in conn.execute(sql, (prefix + "%",))
               if row[0] and row[0].startswith(prefix) and row[0][len(prefix):].isdigit()]
    return f"{prefix}{max([floor, *numbers]) + 1:0{width}d}"


def insert_new(conn: sqlite3.Connection, make_id: Callable[[], str],
               insert: Callable[[str], None]) -> str:
    """Take a new id and insert with it; on a UNIQUE clash take a fresh id and try once more."""
    new_id = make_id()
    try:
        conn.execute("SAVEPOINT new_id")
        insert(new_id)
        conn.execute("RELEASE new_id")
        return new_id
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK TO new_id")
        conn.execute("RELEASE new_id")
    new_id = make_id()
    insert(new_id)
    return new_id

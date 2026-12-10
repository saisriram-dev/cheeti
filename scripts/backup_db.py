"""Back up the Cheeti database while the app runs (sqlite online backup API).

    python scripts/backup_db.py                  # -> backups/cheeti-2026-12-10.db
    python scripts/backup_db.py --out D:/safe    # another folder

Inside Docker:  docker compose exec app python scripts/backup_db.py
                docker compose cp app:/app/backups ./backups
The copy is consistent even while brokers are saving (WAL mode). Keep backups private:
they hold encrypted phone numbers, and the key (cheeti.secret / CHEETI_SECRET) decrypts them.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import store  # noqa: E402


def backup(out_dir: Path, day: date | None = None) -> Path:
    """Copy the live DB to out_dir/cheeti-<date>.db (same day again = replaced). Returns the path."""
    source_path = store.db_path()
    if not Path(source_path).exists():
        raise SystemExit(f"No database at {source_path} yet: nothing to back up.")
    out_dir.mkdir(parents=True, exist_ok=True)
    target_path = out_dir / f"cheeti-{(day or date.today()).isoformat()}.db"
    tmp_path = target_path.with_suffix(".db.part")
    source = store.open_db(source_path)
    target = sqlite3.connect(tmp_path)
    try:
        source.backup(target, pages=256)
    finally:
        target.close()
        source.close()
    tmp_path.replace(target_path)
    return target_path


def check(path: Path) -> dict:
    """Open the backup and count the main tables (proves it is a readable database)."""
    conn = sqlite3.connect(path)
    try:
        ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("brokers", "listings", "clients", "deals") if t in tables}
    finally:
        conn.close()
    return {"integrity": ok, **counts}


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up the Cheeti SQLite database.")
    parser.add_argument("--out", default="backups", help="folder for the backup (default: backups)")
    args = parser.parse_args()
    path = backup(Path(args.out))
    print(f"Backed up {store.db_path()} -> {path}")
    print("Check:", check(path))


if __name__ == "__main__":
    main()

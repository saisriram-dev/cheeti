"""Evaluate the rule parser on eval/test_set.csv and print markdown tables.

Usage (from the repo root):  python eval/run_eval.py [path/to/test_set.csv]

Each row's "expected" is key=value pairs joined by ";". Only listed fields are checked.
"null" means the field must stay empty; "|" separates list values (bhk=2|3).
"Today" is fixed so date answers are stable. Prints only; writes no files.
Failure details are printed for dev rows only, so nobody tunes the parser on heldout rows.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.parse import listing_fields, parse_listing, parse_requirement  # noqa: E402
from app.pipeline import requirement_fields  # noqa: E402

TODAY = "2026-11-29"
DEFAULT_CSV = Path(__file__).resolve().parent / "test_set.csv"
LIST_FIELDS = {("requirement", "bhk"), ("requirement", "localities")}


@dataclass
class Check:
    """One checked field of one row."""

    field: str
    expected: object
    actual: object
    status: str

    @property
    def ok(self) -> bool:
        return self.expected == self.actual

    @property
    def wrong_green(self) -> bool:
        return self.status == "green" and not self.ok


@dataclass
class Row:
    """One test row with its checked fields."""

    id: str
    language: str
    kind: str
    split: str
    text: str
    checks: list[Check] = field(default_factory=list)

    @property
    def exact(self) -> bool:
        return all(c.ok for c in self.checks)


def norm(value) -> object:
    """Comparable form: ints for whole numbers, lowercase strings, tuples for lists."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return tuple(norm(v) for v in value)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return int(value) if float(value).is_integer() else float(value)
    text = str(value).strip()
    try:
        number = float(text)
        return int(number) if number.is_integer() else number
    except ValueError:
        return text.lower()


def parse_expected(raw: str, kind: str) -> dict[str, object]:
    """'bhk=2;locality=Kondapur;deposit=null' -> {'bhk': 2, ...} in comparable form."""
    out: dict[str, object] = {}
    for pair in filter(None, (p.strip() for p in raw.split(";"))):
        name, _, value = pair.partition("=")
        name, value = name.strip(), value.strip()
        if value.lower() in ("null", ""):  # "none" is a real value (parking=none)
            out[name] = None
        elif (kind, name) in LIST_FIELDS:
            out[name] = tuple(norm(v) for v in value.split("|"))
        else:
            out[name] = norm(value)
    return out


def statuses(kind: str, data: dict, found: set[str]) -> dict[str, str]:
    """Chip status per field, as the UI would show it (single reader, no checks)."""
    chips = (requirement_fields(data, found) if kind == "requirement"
             else listing_fields(data, found))
    out = {c["name"]: c["status"] for c in chips}
    for name, value in data.items():  # fields without a chip (e.g. phone_masked)
        out.setdefault(name, "grey" if value in (None, []) else "green")
    return out


def evaluate(raw: dict[str, str]) -> Row:
    """Parse one CSV row and compare it with its expected fields."""
    kind = raw["kind"].strip()
    parser = parse_requirement if kind == "requirement" else parse_listing
    data, found = parser(raw["text"], TODAY)
    status = statuses(kind, data, found)
    row = Row(raw["id"].strip(), raw["language"].strip(), kind, raw["split"].strip().lower(),
              raw["text"])
    for name, expected in parse_expected(raw["expected"], kind).items():
        actual = norm(data.get(name))
        if (kind, name) in LIST_FIELDS and actual is not None and not isinstance(actual, tuple):
            actual = (actual,)
        if actual == ():
            actual = None
        row.checks.append(Check(name, expected, actual, status.get(name, "grey")))
    return row


# ---------------------------------------------------------------- reporting


def pct(hit: int, total: int) -> str:
    return f"{100 * hit / total:.0f}% ({hit}/{total})" if total else "–"


def groups(rows: list[Row]) -> dict[str, list[Row]]:
    """All rows, then by split, then by language (empty groups dropped)."""
    out: dict[str, list[Row]] = {"all": rows}
    for split in ("dev", "heldout"):
        out[split] = [r for r in rows if r.split == split]
    for lang in sorted({r.language for r in rows}):
        out[lang] = [r for r in rows if r.language == lang]
    return {name: rs for name, rs in out.items() if rs}


def summary_table(named: dict[str, list[Row]]) -> list[str]:
    lines = ["| Group | Rows | Field accuracy | Exact-row accuracy | Wrong-but-green |",
             "|---|---|---|---|---|"]
    for name, rows in named.items():
        checks = [c for r in rows for c in r.checks]
        lines.append(
            f"| {name} | {len(rows)} | {pct(sum(c.ok for c in checks), len(checks))} "
            f"| {pct(sum(r.exact for r in rows), len(rows))} "
            f"| {pct(sum(c.wrong_green for c in checks), len(checks))} |")
    return lines


def field_table(named: dict[str, list[Row]]) -> list[str]:
    per: dict[str, dict[str, list[Check]]] = defaultdict(lambda: defaultdict(list))
    for name, rows in named.items():
        for r in rows:
            for c in r.checks:
                per[c.field][name].append(c)
    cols = list(named)
    lines = ["| Field | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for fname in sorted(per):
        cells = [pct(sum(c.ok for c in per[fname][g]), len(per[fname][g])) for g in cols]
        lines.append(f"| {fname} | " + " | ".join(cells) + " |")
    return lines


def failures(rows: list[Row]) -> list[str]:
    """Wrong fields on dev rows only."""
    lines = ["| Row | Lang | Field | Expected | Got | Shown as |", "|---|---|---|---|---|---|"]
    for r in rows:
        if r.split != "dev":
            continue
        for c in r.checks:
            if not c.ok:
                lines.append(f"| {r.id} | {r.language} | {c.field} | {c.expected} "
                             f"| {c.actual} | {c.status}{' ⚠' if c.wrong_green else ''} |")
    return lines if len(lines) > 2 else ["All dev fields correct."]


def main(argv: list[str]) -> int:
    """Run the eval and print the report."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT_CSV
    with path.open(encoding="utf-8", newline="") as fh:
        rows = [evaluate(raw) for raw in csv.DictReader(fh) if (raw.get("id") or "").strip()]
    named = groups(rows)
    report = [
        f"# Cheeti parser eval — {path.name} ({len(rows)} rows, today = {TODAY})", "",
        "Wrong-but-green = checked fields shown green with a wrong value "
        "(includes values invented for fields that should stay empty).", "",
        "## Summary", "", *summary_table(named), "",
        "## Per-field accuracy", "", *field_table(named), "",
        "## Dev failures (heldout details are hidden on purpose)", "", *failures(rows),
    ]
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

"""Evaluate the rule parser on eval/test_set.csv, print markdown tables, write results.json.

Usage (from the repo root):  python eval/run_eval.py [path/to/test_set.csv] [--out results.json]

Each row's "expected" is key=value pairs joined by ";". Only listed fields are checked.
"null" means the field must stay empty; "|" separates list values (bhk=2|3).
"Today" is fixed so date answers are stable.

Scores are printed twice so nothing is hidden:
  raw         = the label exactly as written (case-insensitive),
  normalised  = the LABEL put in canonical form first (never the parser's answer):
                areas through their aliases (KPHB = Kukatpally, "hitechcity" = Hitech City),
                plural tenant words, furnishing words (fully = full, nil = unfurnished),
                deposit "3months" = 3 x rent, case and spaces.
Rows from cheeti_private/real_posts.csv (same columns, if a teammate pasted real posts there)
are tagged split "dev-real" and reported separately; their texts are never written to disk.
Failure details are printed for dev rows only, so nobody tunes the parser on heldout rows.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.parse import localities, listing_fields, parse_full  # noqa: E402
from app.pipeline import requirement_fields  # noqa: E402

TODAY = "2026-11-29"
DEFAULT_CSV = Path(__file__).resolve().parent / "test_set.csv"
DEFAULT_OUT = Path(__file__).resolve().parent / "results.json"
REAL_CSV = ROOT / "cheeti_private" / "real_posts.csv"
LIST_FIELDS = {("requirement", "bhk"), ("requirement", "localities")}
SPLITS = ("dev", "dev-real", "heldout")
TENANT_WORDS = {"bachelors": "bachelor", "families": "family", "anyone": "any"}
FURNISHING_WORDS = {"fully": "full", "fully furnished": "full", "furnished": "full",
                    "semi furnished": "semi", "semi-furnished": "semi", "nil": "unfurnished",
                    "nill": "unfurnished", "none": "unfurnished", "not furnished": "unfurnished",
                    "non furnished": "unfurnished"}
RULES = ["areas compared through their aliases (KPHB = Kukatpally, hitechcity = Hitech City)",
         "plural tenant words (bachelors = bachelor, families = family)",
         "furnishing words (fully = full, semi-furnished = semi, nil/nill = unfurnished)",
         "deposit given as months ('3months') = months x the row's rent",
         "case and spaces"]


@dataclass
class Check:
    """One checked field of one row: raw and normalised expectations."""

    field: str
    expected: object
    expected_norm: object
    actual: object
    status: str

    @property
    def ok_raw(self) -> bool:
        return self.expected == self.actual

    @property
    def ok(self) -> bool:
        return self.expected_norm == self.actual

    @property
    def wrong_green(self) -> bool:
        return self.status == "green" and not self.ok

    @property
    def wrong_amber(self) -> bool:
        """Wrong, but shown amber "check" / red: the broker is told to look."""
        return self.status in ("yellow", "red") and not self.ok and self.actual is not None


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
    text = " ".join(str(value).strip().split())
    try:
        number = float(text)
        return int(number) if number.is_integer() else number
    except ValueError:
        return text.lower()


def _squash(text: str) -> str:
    return re.sub(r"[^a-z]", "", str(text).lower())


def _area_names() -> dict[str, str]:
    """Squashed alias or name -> canonical name, lowercased ('hitechcity' -> 'hitech city')."""
    out: dict[str, str] = {}
    for loc in localities():
        for alias in [loc["name"], *loc["aliases"]]:
            out[_squash(alias)] = loc["name"].lower()
    return out


def norm_label(name: str, value: object, row_expected: dict[str, object]) -> object:
    """A label in canonical form (labels only; the parser's answer is never changed)."""
    if value is None:
        return None
    if isinstance(value, tuple):
        return tuple(norm_label(name, v, row_expected) for v in value)
    if name in ("locality", "localities") and isinstance(value, str):
        return _area_names().get(_squash(value), value)
    if name == "tenant" and isinstance(value, str):
        return TENANT_WORDS.get(value, value)
    if name == "furnishing" and isinstance(value, str):
        return FURNISHING_WORDS.get(value, value)
    if name == "deposit" and isinstance(value, str):
        months = re.fullmatch(r"(\d+(?:\.\d+)?)\s*months?", value)
        rent = row_expected.get("rent")
        if months and isinstance(rent, (int, float)):
            return norm(float(months.group(1)) * rent)
    return value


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


def statuses(kind: str, data: dict, found: set[str], fuzzy: dict) -> dict[str, str]:
    """Chip status per field, as the UI would show it (single reader, fuzzy -> amber)."""
    chips = (requirement_fields(data, found, fuzzy) if kind == "requirement"
             else listing_fields(data, found, fuzzy=fuzzy))
    out = {c["name"]: c["status"] for c in chips}
    for name, value in data.items():  # fields without a chip (e.g. phone_masked)
        out.setdefault(name, "grey" if value in (None, []) else "green")
    return out


def evaluate(raw: dict[str, str], split: str | None = None) -> Row:
    """Parse one CSV row and compare it with its expected fields."""
    kind = raw["kind"].strip()
    data, found, fuzzy = parse_full(raw["text"], TODAY, kind)
    status = statuses(kind, data, found, fuzzy)
    row = Row(raw["id"].strip(), raw["language"].strip(), kind,
              split or raw["split"].strip().lower(), raw["text"])
    expected = parse_expected(raw["expected"], kind)
    for name, value in expected.items():
        actual = norm(data.get(name))
        if (kind, name) in LIST_FIELDS and actual is not None and not isinstance(actual, tuple):
            actual = (actual,)
        if actual == ():
            actual = None
        if isinstance(actual, str) or (isinstance(actual, tuple) and name == "localities"):
            actual = norm_label(name, actual, expected)  # canonical case for area names
        row.checks.append(Check(name, value, norm_label(name, value, expected), actual,
                                status.get(name, "grey")))
    return row


def load_rows(path: Path) -> list[Row]:
    """The test set, plus dev-real rows from cheeti_private/real_posts.csv if present."""
    with path.open(encoding="utf-8", newline="") as fh:
        rows = [evaluate(raw) for raw in csv.DictReader(fh) if (raw.get("id") or "").strip()]
    if path == DEFAULT_CSV and REAL_CSV.is_file():
        with REAL_CSV.open(encoding="utf-8", newline="") as fh:
            rows += [evaluate(raw, "dev-real") for raw in csv.DictReader(fh)
                     if (raw.get("id") or "").strip()]
    return rows


# ---------------------------------------------------------------- reporting


def pct(hit: int, total: int) -> str:
    return f"{100 * hit / total:.0f}% ({hit}/{total})" if total else "–"


def groups(rows: list[Row]) -> dict[str, list[Row]]:
    """All rows, then by split, then by language (empty groups dropped)."""
    out: dict[str, list[Row]] = {"all": rows}
    for split in SPLITS:
        out[split] = [r for r in rows if r.split == split]
    for lang in sorted({r.language for r in rows}):
        out[lang] = [r for r in rows if r.language == lang]
    return {name: rs for name, rs in out.items() if rs}


def group_numbers(rows: list[Row]) -> dict:
    """Counts for one group (the same numbers the tables print)."""
    checks = [c for r in rows for c in r.checks]
    n = len(checks)
    return {"rows": len(rows), "fields": n,
            "field_ok_raw": sum(c.ok_raw for c in checks),
            "field_ok": sum(c.ok for c in checks),
            "exact_rows": sum(r.exact for r in rows),
            "wrong_but_green": sum(c.wrong_green for c in checks),
            "wrong_but_amber": sum(c.wrong_amber for c in checks)}


def summary_table(named: dict[str, list[Row]]) -> list[str]:
    lines = ["| Group | Rows | Field accuracy (raw) | Field accuracy (normalised) "
             "| Exact rows | Wrong-but-green | Wrong but amber/red (caught) |",
             "|---|---|---|---|---|---|---|"]
    for name, rows in named.items():
        g = group_numbers(rows)
        lines.append(
            f"| {name} | {g['rows']} | {pct(g['field_ok_raw'], g['fields'])} "
            f"| {pct(g['field_ok'], g['fields'])} | {pct(g['exact_rows'], g['rows'])} "
            f"| {pct(g['wrong_but_green'], g['fields'])} | {pct(g['wrong_but_amber'], g['fields'])} |")
    return lines


def per_field(named: dict[str, list[Row]]) -> dict[str, dict[str, list[Check]]]:
    per: dict[str, dict[str, list[Check]]] = defaultdict(lambda: defaultdict(list))
    for name, rows in named.items():
        for r in rows:
            for c in r.checks:
                per[c.field][name].append(c)
    return per


def field_table(named: dict[str, list[Row]]) -> list[str]:
    per = per_field(named)
    cols = list(named)
    lines = ["| Field (normalised) | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for fname in sorted(per):
        cells = [pct(sum(c.ok for c in per[fname][g]), len(per[fname][g])) for g in cols]
        lines.append(f"| {fname} | " + " | ".join(cells) + " |")
    return lines


def failures(rows: list[Row]) -> list[str]:
    """Wrong fields on dev and dev-real rows only (values only, never the text)."""
    lines = ["| Row | Split | Lang | Field | Expected | Got | Shown as |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        if r.split not in ("dev", "dev-real"):
            continue
        for c in r.checks:
            if not c.ok:
                lines.append(f"| {r.id} | {r.split} | {r.language} | {c.field} | {c.expected_norm} "
                             f"| {c.actual} | {c.status}{' ⚠' if c.wrong_green else ''} |")
    return lines if len(lines) > 2 else ["All dev fields correct."]


def results_json(path: Path, rows: list[Row], named: dict[str, list[Row]]) -> dict:
    """The printed numbers as JSON (no row texts: dev-real rows may be real posts)."""
    per = per_field(named)
    return {
        "run_on": date.today().isoformat(),
        "today_for_dates": TODAY,
        "csv": path.name,
        "rows": len(rows),
        "dev_real_rows": sum(r.split == "dev-real" for r in rows),
        "normalisation": RULES,
        "summary": {name: group_numbers(rs) for name, rs in named.items()},
        "per_field": {fname: {g: {"ok": sum(c.ok for c in cs), "fields": len(cs)}
                              for g, cs in groups_.items()}
                      for fname, groups_ in sorted(per.items())},
    }


def main(argv: list[str]) -> int:
    """Run the eval, print the report and write results.json."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = list(argv[1:])
    out = DEFAULT_OUT
    if "--out" in args:
        at = args.index("--out")
        out = Path(args[at + 1])
        del args[at:at + 2]
    path = Path(args[0]) if args else DEFAULT_CSV
    rows = load_rows(path)
    named = groups(rows)
    report = [
        f"# Cheeti parser eval — {path.name} ({len(rows)} rows, today = {TODAY}, "
        f"run on {date.today().isoformat()})", "",
        "Raw = labels as written. Normalised = labels put in canonical form first: "
        + "; ".join(RULES) + ".",
        "Wrong-but-green = checked fields shown green with a wrong value "
        "(includes values invented for fields that should stay empty). "
        "Wrong but amber/red = wrong values the chips flag for checking.", "",
        "## Summary", "", *summary_table(named), "",
        "## Per-field accuracy", "", *field_table(named), "",
        "## Dev failures (heldout details are hidden on purpose)", "", *failures(rows),
    ]
    print("\n".join(report))
    out.write_text(json.dumps(results_json(path, rows, named), indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

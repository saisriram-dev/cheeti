"""Smoke test for a running Cheeti app (stdlib only).

Usage:  python scripts/smoke_test.py [base_url] [--live]
Default base_url is http://localhost:8000. Without --live it expects keyless
(demo) mode; with --live it expects Sarvam to be active.
Prints PASS/FAIL per check and exits 1 if anything failed.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

BASE = next((a for a in sys.argv[1:] if a.startswith("http")), "http://localhost:8000").rstrip("/")
LIVE = "--live" in sys.argv
PHONE = re.compile(r"\d{10}")
RESULTS: list[tuple[bool, str]] = []


def call(method: str, path: str, body: Any = None, raw: bytes | None = None,
         headers: dict | None = None) -> tuple[int, bytes]:
    """HTTP request -> (status, body bytes). Never raises on HTTP errors."""
    url = path if path.startswith("http") else BASE + path
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    hdrs = {"User-Agent": "cheeti-smoke-test", **(headers or {})}
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def get_json(method: str, path: str, body: Any = None) -> Any:
    """Request and decode JSON (raises if the status is not 200)."""
    status, data = call(method, path, body)
    if status != 200:
        raise AssertionError(f"HTTP {status}: {data[:120]!r}")
    return json.loads(data)


def check(name: str, fn: Callable[[], Any]) -> Any:
    """Run one check; record and print PASS/FAIL. Returns fn's value (or None)."""
    try:
        value = fn()
        ok, detail = (value is not False), ""
    except Exception as exc:  # any failure is a FAIL line, never a crash
        value, ok, detail = None, False, f" -- {type(exc).__name__}: {exc}"
    RESULTS.append((ok, name))
    print(f"{'PASS' if ok else 'FAIL'}  {name}{detail}", flush=True)
    return value


def expect(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def no_phone(share: dict) -> None:
    """No 10-digit number in any shared text."""
    texts = [share.get("text", ""), share.get("group_text", "")]
    expect(not any(PHONE.search(t.replace(",", "")) for t in texts), "10-digit number found")


# ------------------------------------------------------------------ checks


def page() -> None:
    status, data = call("GET", "/")
    expect(status == 200 and b"Cheeti" in data, f"status {status}")


def health() -> None:
    h = get_json("GET", "/api/health")
    expect(h.get("ok") is True, str(h))
    if LIVE:
        expect(h["stt"] == "sarvam" and h["tts"] == "sarvam" and not h["demo_mode"], str(h))
        print(f"      health: {h}")
    else:
        expect(h["demo_mode"] is True and h["stt"] == "browser" and h["llm"] == "off", str(h))


def samples_list() -> None:
    items = get_json("GET", "/api/samples")
    expect([s["id"] for s in items] == ["s1", "s2", "s3", "s4", "s5"], str(items))


def sample_s1() -> None:
    r = get_json("POST", "/api/samples/s1/run")
    lst = r["listing"]
    expect(lst["locality"] == "Kondapur" and lst["rent"] == 28000 and lst["bhk"] == 2, str(lst))
    names = {m["name"].split()[0] for m in r["matches"]}
    expect({"Priya", "Rahul", "Anjali"} <= names, f"matches {names}")
    no_phone(r["share"])


def sample_listing(sid: str, **want: Any) -> Callable[[], None]:
    def run() -> None:
        r = get_json("POST", f"/api/samples/{sid}/run")
        lst = r["listing"]
        for key, value in want.items():
            expect(lst.get(key) == value, f"{key}={lst.get(key)!r}, want {value!r}")
        expect(r["readback"]["en"] and r["readback"]["te"], "empty readback")
        no_phone(r["share"])
    return run


def sample_s3_missing() -> None:
    r = get_json("POST", "/api/samples/s3/run")
    grey = {f["name"] for f in r["fields"] if f["status"] == "grey"}
    expect({"deposit", "area_sqft"} <= grey, f"grey fields {grey}")


def sample_s5() -> None:
    r = get_json("POST", "/api/samples/s5/run")
    expect(r["kind"] == "requirement", r["kind"])
    ids = [m["listing_id"] for m in r["matches"]]
    expect({"L01", "L02"} <= set(ids), f"matches {ids}")


def typed_listing() -> str:
    text = "2BHK in Madhapur for rent, rent 22 thousand, deposit 44000, car parking, family only"
    r = get_json("POST", "/api/text", {"text": text, "kind": "listing"})
    lst = r["listing"]
    expect(lst["locality"] == "Madhapur" and lst["rent"] == 22000 and lst["bhk"] == 2, str(lst))
    no_phone(r["share"])
    return r["id"]


def typed_phone_masked() -> None:
    text = "1BHK Kondapur rent 12000 owner Ravi phone 98765 43210"
    r = get_json("POST", "/api/text", {"text": text, "kind": "listing"})
    expect(r["listing"]["phone_masked"] == "98XXXXXX10", str(r["listing"]["phone_masked"]))
    no_phone(r["share"])


def amend(listing_id: str) -> Callable[[], None]:
    def run() -> None:
        before = next(x for x in get_json("GET", "/api/listings") if x["id"] == listing_id)
        r = get_json("POST", f"/api/listings/{listing_id}/amend",
                     {"text": "deposit thirty thousand, first floor"})
        after = r["listing"]
        expect(after["deposit"] == 30000 and after["floor"] == 1, str(after))
        changed = {k for k in before if before.get(k) != after.get(k)}
        expect(changed == {"deposit", "floor"}, f"changed {changed}")
    return run


def group_inbox() -> None:
    s = get_json("POST", "/api/samples/group/run")["summary"]
    want = {"messages": 13, "listings_found": 7, "unique_listings": 5,
            "duplicates_merged": 2, "requirements": 1, "voice_notes_skipped": 1}
    bad = {k: s.get(k) for k, v in want.items() if s.get(k) != v}
    expect(not bad, f"wrong {bad}")


def command(text: str, action: str, status: str) -> Callable[[], None]:
    def run() -> None:
        r = get_json("POST", "/api/command", {"text": text})
        expect(r["action"] == action and r["listing"]["status"] == status,
               f"{r.get('action')} / {r.get('listing', {}).get('status')}")
    return run


def today_brief() -> None:
    b = get_json("GET", "/api/brief")
    expect(b["text_en"].strip() and b["text_te"].strip() and "active" in b["stats"], str(b))


def keyless(method: str, path: str, raw: bytes, ctype: str) -> Callable[[], None]:
    def run() -> None:
        status, data = call(method, path, raw=raw, headers={"Content-Type": ctype})
        expect(status == 400 and json.loads(data) == {"error": "key not set"},
               f"{status} {data[:80]!r}")
    return run


def multipart(field: str) -> tuple[bytes, str]:
    """A tiny multipart body with one fake file."""
    b = "smokeboundary"
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"x.wav\"\r\n"
            f"Content-Type: audio/wav\r\n\r\nRIFF\r\n--{b}--\r\n").encode()
    return body, f"multipart/form-data; boundary={b}"


def live_stt() -> None:
    """Send the s3 recording to Sarvam; expect Madhapur in the English transcript."""
    path = Path(__file__).resolve().parent.parent / "app" / "fixtures" / "audio" / "s3.m4a"
    b = "smokeboundary"
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"s3.m4a\"\r\n"
            f"Content-Type: audio/mp4\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{b}--\r\n".encode()
    status, data = call("POST", "/api/stt", raw=body,
                        headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    expect(status == 200, f"HTTP {status} {data[:120]!r}")
    heard = json.loads(data)
    expect("madhapur" in heard["transcript_en"].lower(), heard["transcript_en"])
    print(f"      heard: {heard['transcript_en']}")


def live_tts() -> None:
    status, data = call("POST", "/api/tts", raw=b'{"text": "Kondapur lo 2BHK. Correct-aa?"}',
                        headers={"Content-Type": "application/json"})
    expect(status == 200 and data[:4] == b"RIFF", f"HTTP {status}")


def page_assets() -> list[str]:
    _, html = call("GET", "/")
    return sorted(set(re.findall(r'(?:src|href)="([^"#][^"]*)"', html.decode("utf-8"))))


def asset(url: str) -> Callable[[], None]:
    def run() -> None:
        status, _ = call("GET", url)
        expect(status == 200, f"HTTP {status}")
    return run


def main() -> int:
    print(f"Cheeti smoke test -> {BASE} ({'LIVE' if LIVE else 'KEYLESS'})")
    check("GET / contains 'Cheeti'", page)
    check("GET /api/health ok", health)
    check("GET /api/samples lists s1-s5", samples_list)
    check("s1 -> Kondapur, rent 28000, matches Priya/Rahul/Anjali", sample_s1)
    check("s2 -> 3BHK Gachibowli rent 45000", sample_listing(
        "s2", bhk=3, locality="Gachibowli", rent=45000, furnishing="full"))
    check("s3 -> 1BHK Madhapur rent 15000", sample_listing("s3", bhk=1, locality="Madhapur",
                                                           rent=15000))
    check("s3 -> missing fields shown as 'not said'", sample_s3_missing)
    check("s4 -> 3BHK sale Kukatpally price 1.2 Cr", sample_listing(
        "s4", deal="sale", bhk=3, locality="Kukatpally", price=12000000))
    check("s5 -> requirement, L01 + L02 in top matches", sample_s5)
    new_id = check("POST /api/text typed listing", typed_listing)
    check("POST /api/text phone is masked, not shared", typed_phone_masked)
    if new_id:
        check("amend 'deposit thirty thousand, first floor' changes only those",
              amend(new_id))
    check("group sample: 13 msgs/7 listings/5 unique/2 merged/1 req/1 voice skipped",
          group_inbox)
    check("command 'L06 rented out' -> closed", command("L06 rented out", "closed", "closed"))
    check("command 'L06 available again' -> active",
          command("L06 available again", "reopened", "active"))
    check("GET /api/brief returns text", today_brief)
    if not LIVE:
        check("/api/stt -> 400 key not set", keyless("POST", "/api/stt", *multipart("file")))
        check("/api/notes -> 400 key not set", keyless("POST", "/api/notes", *multipart("files")))
        check("/api/tts -> 400 key not set", keyless(
            "POST", "/api/tts", b'{"text": "hi"}', "application/json"))
    else:
        check("/api/stt real Sarvam call on s3.m4a", live_stt)
        check("/api/tts real Sarvam call returns WAV", live_tts)
    for url in page_assets():
        if not url.startswith("data:") and url not in ("https://fonts.googleapis.com",
                                                       "https://fonts.gstatic.com"):
            check(f"asset 200: {url}", asset(url))
    failed = sum(1 for ok, _ in RESULTS if not ok)
    print(f"\n{len(RESULTS) - failed}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

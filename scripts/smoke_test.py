"""Smoke test for a running Cheeti app (stdlib only).

Usage:  python scripts/smoke_test.py [base_url] [--live]
Default base_url is http://localhost:8000. Without --live it expects keyless
(demo) mode; with --live it expects Sarvam to be active.
Prints PASS/FAIL per check and exits 1 if anything failed.
"""

from __future__ import annotations

import http.cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlparse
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


# ------------------------------------------------------------------ finale (/app, accounts, money)

FORBIDDEN = ("owner", "Anand", "Shalini", "Prakash", "LB01", "LB02", "LB03", "address", "floor",
             "notes", "phone")


class Broker:
    """One logged-in demo broker (its own cookie jar)."""

    def __init__(self, broker_id: str) -> None:
        self.id = broker_id
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        hdrs = {"User-Agent": "cheeti-smoke-test"}
        if body is not None:
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(BASE + path, data=data, method=method, headers=hdrs)
        try:
            with self.opener.open(req, timeout=30) as resp:
                raw, status = resp.read(), resp.status
        except urllib.error.HTTPError as exc:
            raw, status = exc.read(), exc.code
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw

    def ok(self, method: str, path: str, body: Any = None, want: tuple[int, ...] = (200,)) -> Any:
        status, data = self.call(method, path, body)
        expect(status in want, f"{method} {path} -> HTTP {status}: {str(data)[:160]}")
        return data


RAVI, SRI = Broker("B01"), Broker("B02")
FLOW: dict[str, Any] = {}


def app_page() -> None:
    status, data = call("GET", "/app")
    expect(status == 200 and b"Cheeti" in data and b"/static/app/main.js" in data, f"status {status}")


def demo_login() -> None:
    for b in (RAVI, SRI):
        me = b.ok("POST", "/api/auth/demo", {"broker_id": b.id})
        expect(me["id"] == b.id and me["is_demo"] and not me["via_default"], str(me)[:120])
        expect(b.ok("GET", "/api/me")["id"] == b.id, "session not kept")
        expect("phone" not in json.dumps(me).replace("phone_masked", ""), "a phone field in /api/me")
    RAVI.ok("POST", "/api/demo/reset")
    SRI.ok("POST", "/api/demo/reset")


def talk_turns() -> None:
    sid = RAVI.ok("POST", "/api/talk/start", {"kind": "listing"})["session_id"]
    out = RAVI.ok("POST", "/api/talk/turn", {"session_id": sid, "text": "Kondapur lo 2BHK undi"})
    expect(out["asking"] == "rent" and out["state"] == "listening", f"{out['state']} / {out['asking']}")
    out = RAVI.ok("POST", "/api/talk/turn", {"session_id": sid, "text": "iravai enimidi velu"})
    expect(out["asking"] == "extras", out["asking"])
    out = RAVI.ok("POST", "/api/talk/turn", {"session_id": sid, "text": "inka emi ledu"})
    if out["state"] != "saved":
        out = RAVI.ok("POST", "/api/talk/turn", {"session_id": sid, "text": "haan"})
    expect(out["state"] == "saved" and out["result"]["listing"]["rent"] == 28000, out["state"])


def deals_money() -> None:
    deals = RAVI.ok("GET", "/api/deals")
    expect(isinstance(deals, list) and deals, "no demo deals")
    money = RAVI.ok("GET", "/api/money")
    floats = [k for k, v in money.items() if isinstance(v, float)]
    expect(not floats, f"money as floats: {floats}")


def network_opportunities() -> None:
    cards = RAVI.ok("GET", "/api/network/opportunities")
    expect(any(c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur" for c in cards), "no Priya card")
    text = json.dumps(cards)
    bad = [w for w in FORBIDDEN if w.lower() in text.lower()]
    expect(not bad and not PHONE.search(text), f"blind card leaks {bad}")


def privacy_export() -> None:
    data = RAVI.ok("GET", "/api/me/export")
    expect(data and "listings" in json.dumps(data), "empty export")
    over = RAVI.ok("GET", "/api/privacy")
    expect(isinstance(over, dict), str(over)[:80])


def brief_logged_in() -> None:
    b = RAVI.ok("GET", "/api/brief")
    expect(b["text_en"].strip() and "active" in b["stats"], str(b)[:80])


def plans_list() -> None:
    plans = get_json("GET", "/api/plans")
    keys = {p["id"] for p in plans["plans"]}
    expect({"free", "pro", "team"} <= keys, str(keys))


def sandbox_checkout() -> None:
    mode = get_json("GET", "/api/payments/mode")
    if not mode.get("sandbox"):
        print("      (Razorpay keys set: sandbox checkout skipped, no real order made)")
        return
    ck = SRI.ok("POST", "/api/billing/checkout", {"plan": "pro", "period": "month"}, want=(201,))
    FLOW["checkout_id"] = ck.get("id")
    expect(ck["provider"] == "sandbox" and ck["sandbox_note"] == "SANDBOX · no real money moves", str(ck)[:120])
    expect(ck["total_paise"] == ck["amount_paise"] + ck["gst_paise"] and isinstance(ck["total_paise"], int), "math")


def safesplit_flow() -> None:
    """sign -> close -> pay -> release, through the real network + SafeSplit routes."""
    if not get_json("GET", "/api/payments/mode").get("sandbox"):
        print("      (Razorpay keys set: pay + release skipped)")
        return
    SRI.ok("POST", "/api/demo/reset")
    RAVI.ok("POST", "/api/demo/reset")
    card = next(c for c in RAVI.ok("GET", "/api/network/opportunities")
                if c["my_client"]["id"] == "C01" and c["locality"] == "Kondapur")
    intro = RAVI.ok("POST", "/api/network/request", {"opp_id": card["opp_id"], "split_client_pct": 50},
                    want=(201,))["intro_id"]
    SRI.ok("POST", f"/api/network/requests/{intro}/accept", {})
    aid = RAVI.ok("GET", f"/api/trust/codeals/{intro}")["agreement"]["id"]
    RAVI.ok("POST", f"/api/trust/agreements/{aid}/sign", {"pin": "1111"})
    signed = SRI.ok("POST", f"/api/trust/agreements/{aid}/sign", {"pin": "2222"})
    expect(signed["status"] == "signed" and signed["lock_until"], "not signed")
    SRI.ok("POST", "/api/command", {"text": "Kondapur 2BHK rented priya ki"})
    sid = SRI.ok("GET", f"/api/trust/codeals/{intro}")["settlement"]["id"]
    SRI.ok("POST", f"/api/trust/settlements/{sid}/checkout")
    expect(SRI.ok("POST", f"/api/trust/settlements/{sid}/paid")["status"] == "held", "not held")
    RAVI.ok("POST", f"/api/trust/settlements/{sid}/release", {"pin": "1111"})
    done = SRI.ok("POST", f"/api/trust/settlements/{sid}/release", {"pin": "2222"})
    expect(done["status"] == "released", done["status"])
    FLOW["intro"] = intro


def chain_verified() -> None:
    intro = FLOW.get("intro")
    expect(bool(intro), "no SafeSplit flow ran")
    chain = RAVI.ok("GET", f"/api/trust/codeals/{intro}")["chain"]
    expect(chain["ok"] is True and chain["rows"] > 0, str(chain))


def stage_scene() -> None:
    scene = RAVI.ok("POST", "/api/demo/safesplit-scene", want=(201,))
    expect(scene["status"] == "signed" and scene["split_client_pct"] == 50, str(scene)[:120])


def stats_page() -> None:
    s = get_json("GET", "/api/stats")
    expect({"runs", "accuracy", "plans", "safesplit"} <= set(s), str(list(s)))
    expect(s["safesplit"]["ledger"]["verified"] is True, str(s["safesplit"]["ledger"]))
    expect(s["accuracy"]["run_on"], "no eval results")
    expect(not PHONE.search(json.dumps(s)), "10-digit number in stats")


def judge_mode() -> None:
    judge = Broker("B01")
    me = judge.ok("POST", "/api/demo/judge")
    expect(me["id"] == "B01" and me["tour"] == "judge", str(me)[:120])
    expect(judge.ok("GET", "/api/me")["id"] == "B01", "judge session not kept")


# ------------------------------------------------------------------ F15 live sweep

SLOW_MS = 800
SKIP_ROUTES = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
MISSING = "ZZ999"  # a param we could not learn: the route must still answer 4xx, never 5xx
IMPORT_RE = re.compile(r"""(?:from\s*|import\s*\(\s*|^\s*import\s*)["']([^"']+\.(?:js|css))["']""", re.M)
CSS_URL_RE = re.compile(r"""url\(\s*["']?([^"')]+)""")


def learn_ids() -> dict[str, str]:
    """Real ids from this run, so the sweep hits real rows and not only 404 paths."""
    got = {"sample_id": "s1", "listing_id": "L01", "client_id": "C01", "path": "home",
           "checkout_id": FLOW.get("checkout_id") or MISSING}
    deals = RAVI.ok("GET", "/api/deals")
    if deals:
        got["deal_id"] = deals[0]["id"]
    if FLOW.get("intro"):
        co = RAVI.ok("GET", f"/api/trust/codeals/{FLOW['intro']}")
        settlement = co.get("settlement") or {}
        got.update(intro_id=FLOW["intro"], agreement_id=co["agreement"]["id"],
                   settlement_id=settlement.get("id") or MISSING,
                   token=(settlement.get("share_path") or "/pay/" + MISSING).rsplit("/", 1)[-1])
    invoices = SRI.ok("GET", "/api/billing/me").get("invoices") or []
    if invoices:
        got["invoice_id"] = invoices[0]["id"]
    return got


def timed(broker: Broker, path: str) -> tuple[int, float]:
    start = time.perf_counter()
    status, _ = broker.call("GET", path)
    return status, (time.perf_counter() - start) * 1000


def sweep_route(path: str) -> Callable[[], None]:
    """Every broker gets an answer under 800 ms and never a 5xx (a slow one is retried once warm)."""
    def run() -> None:
        for broker in (RAVI, SRI):
            status, ms = timed(broker, path)
            if ms > SLOW_MS:
                status, ms = timed(broker, path)
            expect(status < 500, f"{broker.id}: HTTP {status}")
            expect(ms <= SLOW_MS, f"{broker.id}: {ms:.0f} ms")
    return run


def get_routes() -> list[str]:
    """Every GET route the app serves, its {params} filled with learned ids."""
    spec = get_json("GET", "/openapi.json")
    ids = learn_ids()
    paths = [p for p, ops in spec["paths"].items() if "get" in ops and p not in SKIP_ROUTES]
    return sorted(re.sub(r"\{(\w+)(?::\w+)?\}", lambda m: ids.get(m.group(1), MISSING), p) for p in paths)


def crawl_assets() -> list[str]:
    """Every asset the two pages load, following ES module imports (static and dynamic) and CSS url()."""
    todo: list[tuple[str, str]] = []
    for page_path in ("/", "/app"):
        _, html = call("GET", page_path)
        todo += [(BASE + page_path, ref) for ref in re.findall(r'(?:src|href)="([^"#][^"]*)"', html.decode("utf-8"))]
    seen: set[str] = set()
    while todo:
        parent, ref = todo.pop()
        # '#n' / '%23n' are SVG filter ids inside inline SVG, not files
        if ref.startswith(("data:", "#", "%23")) or ref in ("https://fonts.googleapis.com", "https://fonts.gstatic.com"):
            continue
        url = urljoin(parent, ref)
        if url in seen:
            continue
        seen.add(url)
        if urlparse(url).netloc != urlparse(BASE).netloc or not url.endswith((".js", ".css")):
            continue
        status, body = call("GET", url)
        if status == 200:
            text = body.decode("utf-8", "replace")
            todo += [(url, r) for r in IMPORT_RE.findall(text) + CSS_URL_RE.findall(text)]
    return sorted(u[len(BASE):] if u.startswith(BASE) else u for u in seen
                  if not u.startswith("data:"))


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
    check("GET /app is the phone app", app_page)
    check("demo login: Ravi + Sri sessions (no phone in /api/me)", demo_login)
    check("talk mode: Kondapur 2BHK -> rent? -> extras -> saved (rent 28000)", talk_turns)
    check("deals + money: demo deals, money in integers", deals_money)
    check("network opportunities: Priya card, no forbidden values", network_opportunities)
    check("privacy: export + overview", privacy_export)
    check("brief for a logged-in broker", brief_logged_in)
    check("GET /api/plans: free, pro, team", plans_list)
    check("sandbox checkout: Pro + 18% GST in paise", sandbox_checkout)
    check("SafeSplit: sign -> close -> pay -> release", safesplit_flow)
    check("SafeSplit: trust ledger chain verified", chain_verified)
    for path in check("every GET route listed from /openapi.json", get_routes) or []:
        check(f"route < {SLOW_MS} ms, no 5xx (Ravi + Sri): GET {path}", sweep_route(path))
    check("Stage the SafeSplit scene: signed 50/50", stage_scene)
    check("GET /api/stats: runs, accuracy, plans, SafeSplit, chain verified", stats_page)
    check("Judge mode: fresh demo, in as Ravi", judge_mode)
    if not LIVE:
        check("/api/stt -> 400 key not set", keyless("POST", "/api/stt", *multipart("file")))
        check("/api/notes -> 400 key not set", keyless("POST", "/api/notes", *multipart("files")))
        check("/api/tts -> 400 key not set", keyless(
            "POST", "/api/tts", b'{"text": "hi"}', "application/json"))
    else:
        check("/api/stt real Sarvam call on s3.m4a", live_stt)
        check("/api/tts real Sarvam call returns WAV", live_tts)
    for url in check("crawl / and /app assets (module imports + CSS url())", crawl_assets) or []:
        check(f"asset 200: {url}", asset(url))
    failed = sum(1 for ok, _ in RESULTS if not ok)
    print(f"\n{len(RESULTS) - failed}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

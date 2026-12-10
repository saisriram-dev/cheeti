"""Load test for a running Cheeti (stdlib only): two brokers at once, no cross-broker data.

    docker compose up -d
    python scripts/load_test.py                       # http://localhost:8000, 50 requests each
    python scripts/load_test.py --base https://your-app.onrender.com --per-broker 50

Logs in as demo brokers B01 and B02, fires `--per-broker` requests for each in parallel
(create a listing, list listings, a Talk-mode turn, deals), then checks every listing a
broker created is in their own list and in no one else's. Exit code 1 if anything failed.
Run it against a demo or staging app: it adds real listings for B01 and B02
(More -> Reset demo removes them).
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BROKERS = ("B01", "B02")
AREAS = ("Kondapur", "Gachibowli", "Madhapur", "Kukatpally", "Miyapur")


class Broker:
    """One logged-in demo broker: a cookie jar + the ids of listings it created."""

    def __init__(self, base: str, broker_id: str) -> None:
        self.base = base.rstrip("/")
        self.id = broker_id
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.created: list[str] = []
        self.lock = threading.Lock()

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, object, float]:
        """(status, json, seconds). Never raises for HTTP errors."""
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        start = time.perf_counter()
        try:
            with self.opener.open(req, timeout=60) as res:
                status, raw = res.status, res.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        took = time.perf_counter() - start
        try:
            payload = json.loads(raw or b"null")
        except ValueError:
            payload = None
        return status, payload, took


def login(broker: Broker) -> None:
    status, body, _ = broker.call("POST", "/api/auth/demo", {"broker_id": broker.id})
    if status != 200 or not isinstance(body, dict) or body.get("id") != broker.id:
        raise SystemExit(f"Could not log in as {broker.id}: HTTP {status} {body}")


def one_request(broker: Broker, n: int) -> tuple[str, int, float, str]:
    """Request number n for this broker -> (kind, status, seconds, problem or '')."""
    kind = ("create", "list", "talk", "deals")[n % 4]
    if kind == "create":
        text = f"{AREAS[n % len(AREAS)]} lo 2BHK, rent {20 + n} thousand, family only"
        status, body, took = broker.call("POST", "/api/text", {"text": text, "kind": "listing"})
        if status == 200 and isinstance(body, dict) and body.get("id"):
            with broker.lock:
                broker.created.append(body["id"])
            return kind, status, took, ""
        return kind, status, took, f"create failed: {str(body)[:120]}"
    if kind == "list":
        status, body, took = broker.call("GET", "/api/listings")
        ok = status == 200 and isinstance(body, list)
        return kind, status, took, "" if ok else f"list failed: {str(body)[:120]}"
    if kind == "talk":
        status, body, took = broker.call("POST", "/api/talk/start", {"kind": "listing"})
        if status != 200 or not isinstance(body, dict):
            return kind, status, took, f"talk start failed: {str(body)[:120]}"
        sid = body.get("session_id", "")
        status, body, more = broker.call("POST", "/api/talk/turn",
                                         {"session_id": sid, "text": "Kondapur lo 2BHK undi"})
        return kind, status, took + more, "" if status == 200 else f"talk turn failed: {str(body)[:120]}"
    status, body, took = broker.call("GET", "/api/deals")
    if status != 200 or not isinstance(body, list):
        return kind, status, took, f"deals failed: {str(body)[:120]}"
    status, money, more = broker.call("GET", "/api/money")
    return kind, status, took + more, "" if status == 200 else f"money failed: {str(money)[:120]}"


def pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def main() -> int:
    parser = argparse.ArgumentParser(description="Parallel load test for a running Cheeti.")
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--per-broker", type=int, default=50)
    args = parser.parse_args()

    brokers = [Broker(args.base, b) for b in BROKERS]
    for broker in brokers:
        login(broker)
    jobs = [(broker, n) for n in range(args.per_broker) for broker in brokers]
    print(f"Sending {len(jobs)} requests ({args.per_broker} per broker, all in parallel) to {args.base} …")
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        results = list(pool.map(lambda job: one_request(*job), jobs))
    wall = time.perf_counter() - start

    errors = [f"{kind}: HTTP {status} {problem}" for kind, status, _, problem in results if problem]
    times = [took for _, _, took, _ in results]

    # cross-broker check: each broker sees all of its own new listings and none of the other's
    seen = {}
    for broker in brokers:
        status, body, _ = broker.call("GET", "/api/listings")
        seen[broker.id] = {item["id"] for item in body} if status == 200 else set()
    leaks = []
    for broker in brokers:
        missing = set(broker.created) - seen[broker.id]
        if missing:
            leaks.append(f"{broker.id} can't see its own {sorted(missing)[:5]}")
        for other in brokers:
            if other is not broker and set(broker.created) & seen[other.id]:
                leaks.append(f"{other.id} sees {broker.id}'s {sorted(set(broker.created) & seen[other.id])[:5]}")

    created = {b.id: len(b.created) for b in brokers}
    all_ids = [i for b in brokers for i in b.created]
    if len(all_ids) != len(set(all_ids)):
        leaks.append("two new listings got the same id")

    print(f"Done in {wall:.1f} s · listings created {created}")
    print(f"Time per request: p50 {statistics.median(times) * 1000:.0f} ms · "
          f"p95 {pct(times, 95) * 1000:.0f} ms · max {max(times) * 1000:.0f} ms")
    print(f"Errors: {len(errors)}")
    for line in errors[:10]:
        print("  ", line)
    print("Cross-broker data: " + ("NONE (each broker sees only their own)" if not leaks else "PROBLEM"))
    for line in leaks:
        print("  ", line)
    return 0 if not errors and not leaks else 1


if __name__ == "__main__":
    sys.exit(main())

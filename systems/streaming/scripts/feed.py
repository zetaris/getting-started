"""The messages the test sends: IoT-shaped readings with a sequence id.

The default feed is a saved snapshot of a public REST feed (fixtures/), replayed from the file, so every run
sends the same messages and the counts can be checked. The snapshot is made once with `fetch`; the test never
calls the feed. A synthetic generator is the fallback, and works with no file at all.

    python3 systems/streaming/scripts/feed.py show --count 3              # print three messages
    python3 systems/streaming/scripts/feed.py fetch --date 2026-12-09     # refresh the snapshot (public API, two calls)

Message shape: {"id": <sequence from 1>, "device_id": ..., "ts": ..., "metric": ..., "value": <float>}.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent / "fixtures"
SNAPSHOT = FIXTURES / "air-temperature-snapshot.json"
FEED_URL = "https://api-open.data.gov.sg/v2/real-time/api/air-temperature"
METRIC = "air_temperature"


def load_snapshot(path: Path = SNAPSHOT) -> list[dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    readings = doc["readings"]
    if not readings or not all({"device_id", "ts", "value"} <= set(r) for r in readings):
        raise ValueError(f"{path.name} is not a feed snapshot")
    return readings


def synthetic_readings(n: int = 200) -> list[dict]:
    """A repeatable stand-in: twelve devices, one reading a minute each, a slow drift."""
    out = []
    for i in range(n):
        minute, dev = divmod(i, 12)
        out.append({"device_id": f"D{dev + 1:02d}", "ts": f"2026-01-01T{minute // 60 % 24:02d}:{minute % 60:02d}:00+00:00",
                    "value": round(20.0 + dev * 0.1 + (minute % 30) * 0.05, 2)})
    return out


def readings_for(feed: str) -> list[dict]:
    return synthetic_readings() if feed == "synthetic" else load_snapshot()


def messages(readings: list[dict], first_id: int, count: int) -> list[dict]:
    """`count` messages with ids first_id, first_id+1, ... Readings repeat if the ids run past the snapshot."""
    if first_id < 1 or count < 0:
        raise ValueError("first_id starts at 1 and count cannot be negative")
    out = []
    for i in range(first_id, first_id + count):
        r = readings[(i - 1) % len(readings)]
        out.append({"id": i, "device_id": r["device_id"], "ts": r["ts"], "metric": METRIC, "value": float(r["value"])})
    return out


def summary(msgs: list[dict]) -> dict:
    ids = [m["id"] for m in msgs]
    return {"count": len(ids), "distinct_ids": len(set(ids)), "id_sum": sum(ids),
            "first_id": min(ids) if ids else None, "last_id": max(ids) if ids else None}


def _get(url: str, user_agent: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def fetch(date: str, pages: int, user_agent: str, out: Path = SNAPSHOT) -> int:
    """Save `pages` pages of one past day, oldest reading first. A day comes in pages of 25 timestamps."""
    base = f"{FEED_URL}?{urllib.parse.urlencode({'date': date})}"
    readings: list[dict] = []
    token = ""
    meta: dict = {}
    for page in range(pages):
        url = base + (f"&paginationToken={urllib.parse.quote(token)}" if token else "")
        data = _get(url, user_agent)["data"]
        meta = {"reading_type": data.get("readingType"), "reading_unit": data.get("readingUnit")}
        for block in data["readings"]:
            for item in block["data"]:
                readings.append({"device_id": item["stationId"], "ts": block["timestamp"], "value": item["value"]})
        token = data.get("paginationToken") or ""
        if not token:
            break
        if page + 1 < pages:
            time.sleep(1.5)  # be gentle: the API is rate limited
    readings.sort(key=lambda r: (r["ts"], r["device_id"]))
    doc = {"about": "A saved snapshot of a public REST feed of air temperature readings, replayed by the streaming test.",
           "source": FEED_URL, "licence": "Singapore Open Data Licence v1.0 (https://data.gov.sg/open-data-licence)",
           "date": date, **meta, "readings": readings}
    out.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    return len(readings)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sh = sub.add_parser("show")
    sh.add_argument("--feed", default="singapore-air-temperature", choices=["singapore-air-temperature", "synthetic"])
    sh.add_argument("--first-id", type=int, default=1)
    sh.add_argument("--count", type=int, default=3)
    fe = sub.add_parser("fetch")
    fe.add_argument("--date", required=True, help="a past day, YYYY-MM-DD")
    fe.add_argument("--pages", type=int, default=2)
    fe.add_argument("--user-agent", required=True, help="an app name and a contact, for example 'my-test/1.0 (name@example.org)'")
    a = ap.parse_args()
    if a.cmd == "show":
        for m in messages(readings_for(a.feed), a.first_id, a.count):
            print(json.dumps(m))
        return 0
    n = fetch(a.date, a.pages, a.user_agent)
    print(f"Saved {n} readings to {SNAPSHOT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

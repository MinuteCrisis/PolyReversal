"""Observe the public Polymarket price endpoint for reference research."""
import argparse
import json
import math
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .collector import COINS

URL = "https://polymarket.com/api/crypto/crypto-price"


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def endpoint(coin, start, end):
    if coin not in COINS or start % 900 or end != start+900:
        raise ValueError("Expected a configured 15-minute market")
    return URL+"?"+urllib.parse.urlencode({"symbol": coin, "eventStartTime": iso(start),
                                           "variant": "fifteen", "endDate": iso(end)})


def fetch(market):
    coin, start, end = market["coin"], market["start"], market["end"]
    request = urllib.request.Request(endpoint(coin, start, end),
        headers={"User-Agent": "PolyReversal-research/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = json.load(response)
        received = time.time()
        opening, close = payload.get("openPrice"), payload.get("closePrice")
        if (not isinstance(opening, (float, int)) or isinstance(opening, bool)
                or not math.isfinite(opening) or opening <= 0):
            raise ValueError("Invalid opening price")
        if close is not None and (isinstance(close, bool) or not isinstance(close, (float, int))
                                  or not math.isfinite(close) or close <= 0):
            raise ValueError("Invalid closing price")
        return {"market": market["market"], "coin": coin, "start": start, "end": end,
                "received": received, "open": opening, "close": close,
                "completed": payload.get("completed"), "incomplete": payload.get("incomplete"),
                "cached": payload.get("cached"), "api_timestamp": payload.get("timestamp")}
    except urllib.error.HTTPError as exc:
        return {"market": market["market"], "coin": coin, "error": "HTTPError", "http_status": exc.code}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return {"market": market["market"], "coin": coin, "error": type(exc).__name__}


def markets(path, now, recent):
    if recent < 0:
        raise ValueError("Recent count must be nonnegative")
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        result = []
        for coin in COINS:
            rows = db.execute("""SELECT payload,outcome FROM markets
                WHERE json_extract(payload,'$.coin')=? AND json_extract(payload,'$.start')<=?
                ORDER BY json_extract(payload,'$.start') DESC LIMIT ?""", (coin, now, recent+1))
            for raw, outcome in rows:
                m = json.loads(raw)
                if (m.get("slug") != f"{coin.lower()}-updown-15m-{int(m['start'])}"
                        or m["end"] != m["start"]+900):
                    continue
                result.append({"market": m["market"], "coin": coin, "start": m["start"],
                               "end": m["end"], "outcome": outcome})
    return result


def run(source, destination, recent=3):
    selected = markets(source, time.time(), recent)
    with ThreadPoolExecutor(max_workers=3) as pool:
        observations = list(pool.map(fetch, selected))
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS observations (
            market TEXT, received REAL, payload TEXT NOT NULL, PRIMARY KEY(market,received))""")
        db.executemany("INSERT OR IGNORE INTO observations VALUES (?,?,?)",
            [(r["market"], r["received"], json.dumps(r, allow_nan=False))
             for r in observations if "received" in r])
    outcomes = {m["market"]: m["outcome"] for m in selected}
    counts = Counter()
    http_errors = Counter()
    mismatches = []
    for r in observations:
        if "error" in r:
            counts["errors"] += 1
            if "http_status" in r:
                http_errors[r["http_status"]] += 1
        elif r["completed"] is True and r["close"] is not None and outcomes.get(r["market"]) in ("UP", "DOWN"):
            predicted = "UP" if r["close"] >= r["open"] else "DOWN"
            counts["compared"] += 1
            if predicted != outcomes[r["market"]]:
                counts["mismatches"] += 1
                mismatches.append(r["market"])
        else:
            counts["unresolved_or_incomplete"] += 1
    return {"counts": counts, "http_errors": http_errors, "mismatches": mismatches,
            "warning": "Public endpoint behavior is unverified. Agreement with outcomes does not "
                       "prove exact settlement sampling. Observations are never used for trading."}


def audit(source, observations):
    """Compare stored endpoint observations with resolved market metadata."""
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        markets_by_id = {market: (json.loads(raw), outcome) for market, raw, outcome in
                         db.execute("SELECT id,payload,outcome FROM markets")}
    grouped = {}
    with closing(sqlite3.connect(Path(observations).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        for market, raw in db.execute("SELECT market,payload FROM observations ORDER BY received"):
            grouped.setdefault(market, []).append(json.loads(raw))
    counts = Counter()
    details = []
    for market, rows in grouped.items():
        metadata, outcome = markets_by_id.get(market, ({}, None))
        valid = [r for r in rows if r.get("market") == market
                 and all(r.get(k) == metadata.get(k) for k in ("coin", "start", "end"))
                 and r.get("received", 0) >= metadata.get("end", float("inf"))
                 and r.get("completed") is True and r.get("incomplete") is not True
                 and isinstance(r.get("close"), (int, float)) and not isinstance(r["close"], bool)
                 and math.isfinite(r["close"]) and r["close"] > 0
                 and isinstance(r.get("open"), (int, float)) and not isinstance(r["open"], bool)
                 and math.isfinite(r["open"]) and r["open"] > 0]
        counts["observations"] += len(rows)
        counts["eligible_observations"] += len(valid)
        if not valid or outcome not in ("UP", "DOWN"):
            counts["unresolved_or_unusable_markets"] += 1
            continue
        first, latest = valid[0], valid[-1]
        predicted = "UP" if latest["close"] >= latest["open"] else "DOWN"
        ref = (metadata.get("reference_opening") or {}).get("price")
        opening_rows = [r for r in rows if r.get("market") == market
                        and all(r.get(k) == metadata.get(k) for k in ("coin", "start", "end"))
                        and isinstance(r.get("open"), (int, float)) and not isinstance(r["open"], bool)
                        and math.isfinite(r["open"]) and r["open"] > 0]
        opens = [r["open"] for r in opening_rows]
        counts["compared_markets"] += 1
        counts["mismatches"] += int(predicted != outcome)
        details.append({"market": market, "coin": latest["coin"], "outcome": outcome,
                        "predicted": predicted, "mismatch": predicted != outcome,
                        "observations": len(valid), "open": latest["open"],
                        "close": latest["close"],
                        "opening_observations": len(opens),
                        "opening_drift_bps": (max(opens)-min(opens))/opens[0]*10000,
                        "reference_open_difference_bps":
                            (latest["open"]-ref)/ref*10000 if isinstance(ref, (int, float)) and ref > 0 else None})
    return {"counts": dict(counts), "markets": details,
            "warning": "Endpoint values and published opening metadata are retrospective evidence. "
                       "Agreement does not establish a timely settlement feed."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--observations", default="data/ptb-observations.sqlite")
    p.add_argument("--recent", type=int, default=3)
    p.add_argument("--audit", action="store_true", help="Audit stored observations without network requests")
    p.add_argument("--interval", type=float, help="Repeat observation after this many seconds")
    a = p.parse_args()
    if a.interval is not None and (a.interval <= 0 or a.audit):
        p.error("Interval must be positive and cannot be combined with --audit")
    if a.interval is None:
        result = audit(a.db, a.observations) if a.audit else run(a.db, a.observations, a.recent)
        print(json.dumps(result, indent=2))
        return
    from .supervisor import exclusive
    path = Path(a.observations)
    with exclusive(path.with_suffix(path.suffix+".lock")):
        blocked = path.with_suffix(path.suffix+".blocked.json")
        try:
            while True:
                if blocked.exists():
                    time.sleep(60)
                    continue
                # Include the previous interval so completed prices are observed.
                result = run(a.db, a.observations, max(1, a.recent))
                print(json.dumps(result), flush=True)
                status = next((s for s in (403, 429) if result["http_errors"].get(s)), None)
                if status:
                    blocked.write_text(json.dumps({"status": status, "time": time.time(),
                        "reason": "Endpoint denied or rate-limited access. Review before removing this file."}), encoding="utf-8")
                    print(f"PTB observation paused after HTTP {status}. Review the blocked marker.", flush=True)
                time.sleep(a.interval)
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()

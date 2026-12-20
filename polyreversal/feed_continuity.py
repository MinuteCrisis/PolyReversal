"""Report recent per-market collection gaps without changing source data."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def gaps(timestamps, start, end):
    points = [start, *sorted(t for t in timestamps if start <= t <= end), end]
    return [(a, b, b-a) for a,b in zip(points, points[1:])]


def inspect(path, now, hours=1, max_gap=15):
    if hours <= 0 or max_gap <= 0:
        raise ValueError("Hours and maximum gap must be positive")
    start = now-hours*3600
    results = []
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        markets = db.execute("""SELECT id,payload FROM markets
            WHERE json_extract(payload,'$.end') > ?
            AND json_extract(payload,'$.start') < ?""", (start, now))
        for market, payload in markets:
            meta = json.loads(payload)
            left, right = max(start, meta["start"]), min(now, meta["end"])
            stamps = [r[0] for r in db.execute(
                "SELECT ts FROM snapshots WHERE market=? AND ts>=? AND ts<=? ORDER BY ts",
                (market, left, right))]
            missing = [(a,b,d) for a,b,d in gaps(stamps, left, right) if d > max_gap]
            results.append({"market": market, "coin": meta["coin"], "snapshots": len(stamps),
                            "largest_gap_seconds": max((d for _,_,d in gaps(stamps, left, right)), default=0),
                            "gaps": [{"start": a, "end": b, "seconds": d} for a,b,d in missing]})
    return {"as_of": now, "window_hours": hours, "max_gap_seconds": max_gap,
            "markets_checked": len(results), "markets_with_gaps": sum(bool(r["gaps"]) for r in results),
            "markets": results, "scope": "Discovered markets only. Missing discoveries require a separate inventory check."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=1)
    p.add_argument("--max-gap", type=float, default=15)
    a = p.parse_args()
    print(json.dumps(inspect(a.db, time.time(), a.hours, a.max_gap), indent=2))


if __name__ == "__main__":
    main()

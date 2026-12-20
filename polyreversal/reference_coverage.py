"""Audit reference inputs and provenance for recorded predictive snapshots."""
import argparse
import json
import math
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

from .reference_alignment import classify


def inspect(path, since, until):
    counts = Counter()
    assets = {}
    previous = {}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        has_openings = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='reference_openings'").fetchone())
        openings = {(c,s,t): (o,p) for c,s,t,o,p in db.execute(
            "SELECT coin,source,start,observed,price FROM reference_openings WHERE start>=? AND start<=?",
            (since-900, until))} if has_openings else {}
        rows = db.execute("""SELECT s.market,s.ts,s.payload,m.payload FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE s.ts>=? AND s.ts<=?
            ORDER BY s.market,s.ts""", (since, until))
        for market, ts, raw, meta_raw in rows:
            row, meta = json.loads(raw), json.loads(meta_raw)
            coin, source = row["coin"], row.get("reference_source")
            bucket = assets.setdefault(coin, Counter())
            label = classify(coin, meta.get("rules"), source)
            opening = openings.get((coin, source, row["start"]))
            recorded_opening = bool(opening and opening[0] <= ts and row.get("opening") == opening[1])
            published = recorded_opening and source == "chainlink_twap"
            has_ref = bool(row.get("underlying") and row.get("opening"))
            key = (market, source)
            history = [(t,p) for t,p in previous.get(key, []) if ts-t <= 180]
            if source and row.get("underlying"):
                history.append((ts, row["underlying"]))
            previous[key] = history
            moves = [(math.log(b/a), y-x) for (x,a),(y,b) in zip(history,history[1:])
                     if 0 < y-x <= 15]
            vol_available = any(abs(dx) > 1e-10 for dx, _ in moves)
            flags = ["snapshots", "alignment_"+label, "reference_available" if has_ref else "reference_missing",
                     "published_opening" if published else
                     "proxy_opening" if recorded_opening else "opening_unverified",
                     "distance_vol_inputs" if has_ref and vol_available else "distance_vol_unavailable"]
            counts.update(flags)
            bucket.update(flags)
    return {"since": since, "until": until, "counts": counts, "by_coin": assets,
            "warning": "Source labels and published opening matches do not verify the exact settlement "
                       "tick. Feature availability is an input diagnostic, not feature attribution."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=1)
    a = p.parse_args()
    if a.hours <= 0:
        p.error("Hours must be positive")
    now = time.time()
    print(json.dumps(inspect(a.db, now-a.hours*3600, now), indent=2))


if __name__ == "__main__":
    main()

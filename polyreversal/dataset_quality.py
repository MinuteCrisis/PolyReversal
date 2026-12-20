"""Measure signal eligibility and book continuity before interpreting replays."""
import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path


def inspect(db_path, entry=.2, min_remaining=300):
    counts = Counter()
    by_coin = defaultdict(Counter)
    gaps = []
    with sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        for market, in db.execute("SELECT id FROM markets WHERE outcome IS NOT NULL"):
            rows = [json.loads(p) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            if not rows:
                counts["no_books"] += 1
                continue
            coin = rows[0]["coin"]
            bucket = by_coin[coin]
            counts["markets_with_books"] += 1
            bucket["markets_with_books"] += 1
            i = next((i for i,r in enumerate(rows) if r["end"]-r["ts"] >= min_remaining
                      and any(r[k]["asks"] and r[k]["asks"][0]["price"] <= entry
                              for k in ("up", "down"))), None)
            if i is None:
                counts["no_eligible_quote"] += 1
                continue
            counts["eligible_quote"] += 1
            bucket["eligible_quote"] += 1
            tail = rows[i:]
            gap = max([tail[-1]["end"]-tail[-1]["ts"]]+
                      [b["ts"]-a["ts"] for a,b in zip(tail, tail[1:])])
            gaps.append(gap)
            for limit in (15, 30, 60, 120):
                if gap <= limit:
                    counts[f"continuous_{limit}s"] += 1
                    bucket[f"continuous_{limit}s"] += 1
    gaps.sort()
    quantiles = {str(p): gaps[int(p*(len(gaps)-1))] for p in (.5, .75, .9, .95)} if gaps else {}
    return {"entry": entry, "counts": counts, "by_coin": by_coin, "largest_gap_quantiles": quantiles}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--entry", type=float, default=.2)
    args = p.parse_args()
    report = inspect(args.db, args.entry)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

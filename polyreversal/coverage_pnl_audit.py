"""Measure how simulated returns vary with retrospective book-path gaps."""
import argparse
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from .collector import COINS
from .models import Snapshot
from .opportunity_audit import audit_market
from .rebound_entry import first_signal
from .simulator import Config


def gap_bucket(gap):
    for limit in (5, 15, 60):
        if gap <= limit:
            return f"up_to_{limit}s"
    return "over_60s"


def inspect_market(history, outcome, config=Config()):
    history = sorted(history, key=lambda s: s.ts)
    index = first_signal(history, config)
    if index is None or outcome not in ("UP", "DOWN"):
        return None
    tail = history[index:]
    gap = max([tail[-1].end-tail[-1].ts] +
              [b.ts-a.ts for a, b in zip(tail, tail[1:])])
    # The broad gap allowance is for diagnosis only. It does not make
    # missing quotes executable or establish what happened in the gaps.
    result = audit_market(history, outcome, config, max_gap=float("inf"))
    return {"coin": tail[0].coin, "gap": gap, "bucket": gap_bucket(gap),
            "pnl": result["pnl"], "outcome": result["status"]}


def summarize(records):
    buckets = defaultdict(lambda: {"signals": 0, "pnl": 0.0, "outcomes": defaultdict(int)})
    for r in records:
        group = buckets[r["bucket"]]
        group["signals"] += 1
        group["pnl"] += r["pnl"]
        group["outcomes"][r["outcome"]] += 1
    return dict(buckets)


def run(path):
    records = []
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        markets = db.execute("SELECT id,outcome,json_extract(payload,'$.coin') FROM markets "
                             "WHERE outcome IS NOT NULL").fetchall()
        for market, outcome, coin in markets:
            if coin not in COINS:
                continue
            history = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            result = inspect_market(history, outcome)
            if result:
                records.append(result)
    return {"signals": len(records), "by_gap": summarize(records),
            "warning": "Gap buckets use future path information and cannot be entry filters. "
                       "Isolated simulations omit portfolio competition and missing price moves."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = run(args.db)
    Path(args.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

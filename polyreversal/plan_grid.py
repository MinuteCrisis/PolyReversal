"""Replay the original plan's entry, pair-cost and time-remaining grid."""
import argparse
import json
import os
import sqlite3
from dataclasses import replace
from itertools import product
from pathlib import Path

from .models import Snapshot
from .pnl_optimizer import search
from .simulator import Config


def plan_candidates(base=Config()):
    for entry, target, remaining in product(
            (.10, .15, .20, .25, .30, .35, .40),
            (.40, .50, .60, .70, .80, .90, .95),
            (180, 300, 480, 600)):
        if entry < target:
            yield replace(base, entry=entry, pair_target=target, min_remaining=remaining)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--min-trades", type=int, default=10)
    parser.add_argument("--workers", type=int, default=max(1, min(4, (os.cpu_count() or 2)-1)))
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots ORDER BY ts,market")]
    report = search(rows, outcomes, times, min_trades=args.min_trades,
                    configurations=plan_candidates(), workers=args.workers)
    report["grid"] = "Original plan entry, combined cost and minimum remaining time"
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

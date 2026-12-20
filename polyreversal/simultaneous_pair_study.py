"""Isolated research on simultaneous complementary-token purchases."""
import argparse
import json
import sqlite3
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .target_selection import buy_cost


def replay(history, outcome, quantity=5, ceiling=.99, latency=1, max_age=15):
    """Submit both FOK legs at the first qualifying quote, with independent fills."""
    if quantity <= 0 or not 0 < ceiling < 1 or latency < 0 or max_age <= 0:
        raise ValueError("Invalid execution settings")
    if outcome not in ("UP", "DOWN"):
        return None
    history = sorted(history, key=lambda s: s.ts)
    for i, signal in enumerate(history):
        if quantity < max(signal.min_up, signal.min_down):
            continue
        if not signal.up.asks or not signal.down.asks:
            continue
        limits = [signal.up.asks[0].price, signal.down.asks[0].price]
        quoted = [buy_cost(signal.book(side), quantity, limit, signal.fee_rate)
                  for side, limit in zip(("UP", "DOWN"), limits)]
        if any(v is None for v in quoted) or sum(quoted) > quantity*ceiling+1e-9:
            continue
        execution = next((s for s in history[i+1:] if s.ts >= signal.ts+latency), None)
        if execution is None:
            return {"market": signal.market, "status": "censored", "pnl": None}
        costs = [None, None]
        if (execution.ts < signal.end and execution.ts-signal.ts-latency <= max_age
                and quantity >= max(execution.min_up, execution.min_down)):
            costs = [buy_cost(execution.book(side), quantity, limit, execution.fee_rate)
                     for side, limit in zip(("UP", "DOWN"), limits)]
        payout = quantity if costs[0 if outcome == "UP" else 1] is not None else 0
        filled = sum(c is not None for c in costs)
        return {"market": signal.market, "status": ("unfilled", "single_leg", "paired")[filled],
                "signal_ts": signal.ts, "pnl": payout-sum(c for c in costs if c is not None),
                "quoted_pnl": quantity-sum(quoted), "costs": costs}
    return None


def run(path, ceiling=.99):
    records = []
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT s.market,s.payload,m.outcome FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IN ('UP','DOWN')
            ORDER BY s.market,s.ts""")
        for _, group in groupby(rows, lambda r: r[0]):
            group = list(group)
            result = replay([Snapshot.parse(json.loads(r[1])) for r in group], group[0][2], ceiling=ceiling)
            if result:
                records.append(result)
    statuses = {k: sum(r["status"] == k for r in records)
                for k in ("paired", "single_leg", "unfilled", "censored")}
    return {"ceiling": ceiling, "signals": len(records), "status_counts": statuses,
            "net_pnl": sum(r["pnl"] for r in records if r["pnl"] is not None),
            "warning": "Exploratory isolated top-price FOK orders; no atomic execution, "
                       "queue, portfolio capital or live execution verification."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--ceiling", type=float, default=.99)
    args = parser.parse_args()
    print(json.dumps(run(args.db, args.ceiling), indent=2))

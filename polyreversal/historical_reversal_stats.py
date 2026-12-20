"""Historical sequential quote opportunity diagnostics. No orders or source writes."""
import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path

from .models import Snapshot, opposite
from .reversal_graph_audit import executable_cost


def inspect_path(history, quantity=5, latency=1, entry=.20, max_gap=15):
    rows = sorted(history, key=lambda s: s.ts)
    if not rows:
        return None
    first = None
    for i, s in enumerate(rows):
        if s.ts >= s.end:
            break
        choices = [(s.book(side).asks[0].price, side) for side in ("UP", "DOWN")
                   if s.book(side).asks and s.book(side).asks[0].price <= entry]
        if choices:
            price, side = min(choices)
            first = (i, price, side)
            break
    if first is None:
        return None
    i, price, side = first
    s = rows[i]
    gaps = [b.ts-a.ts for a,b in zip(rows[i:], rows[i+1:])]
    gap = max(gaps+[max(0, s.end-rows[-1].ts)])
    result = {"market": s.market, "coin": s.coin, "ts": s.ts, "side": side,
              "entry_ask": price, "largest_gap": gap,
              "hour_utc": datetime.fromtimestamp(s.ts, timezone.utc).hour}
    past = [r.book(side).asks[0].price for r in rows[:i+1]
            if s.ts-60 <= r.ts <= s.ts and r.book(side).asks]
    spread = max(past)-min(past) if len(past) >= 2 else None
    result["volatility_band"] = ("unknown" if spread is None else
                                 "low" if spread < .05 else "high")
    if gap > max_gap:
        return {**result, "status": "censored"}
    fill = next((r for r in rows[i+1:] if r.ts >= s.ts+latency), None)
    cost = executable_cost(fill, side, quantity, price) if fill and fill.ts < s.end else None
    if cost is None:
        return {**result, "status": "entry_unfilled"}
    other = opposite(side)
    for j, r in enumerate(rows):
        if r.ts <= fill.ts or r.ts >= s.end or not r.book(other).asks:
            continue
        limit = r.book(other).asks[0].price
        if limit > entry:
            continue
        arrival = next((v for v in rows[j+1:] if v.ts >= r.ts+latency), None)
        hedge = executable_cost(arrival, other, quantity, limit) if arrival and arrival.ts < s.end else None
        if hedge is not None and cost+hedge < quantity:
            return {**result, "status": "pair_quote", "pair_cost": cost+hedge,
                    "pair_profit": quantity-cost-hedge, "seconds": arrival.ts-fill.ts}
    return {**result, "status": "no_pair_quote", "first_cost": cost}


def summarize(records):
    counts = Counter(r["status"] for r in records)
    pairs = [r for r in records if r["status"] == "pair_quote"]
    return {"signals": len(records), "statuses": dict(counts),
            "mean_pair_cost": sum(r["pair_cost"] for r in pairs)/len(pairs) if pairs else None,
            "mean_pair_profit": sum(r["pair_profit"] for r in pairs)/len(pairs) if pairs else None,
            "mean_pair_seconds": sum(r["seconds"] for r in pairs)/len(pairs) if pairs else None}


def run(path):
    records = []
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        cursor = db.execute("SELECT market,payload FROM snapshots ORDER BY market,ts")
        for _, group in groupby(cursor, key=lambda row: row[0]):
            history = [Snapshot.parse(json.loads(row[1])) for row in group]
            result = inspect_path(history)
            if result:
                records.append(result)
    return {"source": str(path), "overall": summarize(records),
            "by_coin": {k: summarize([r for r in records if r["coin"] == k])
                        for k in sorted({r["coin"] for r in records})},
            "by_hour_utc": {str(k): summarize([r for r in records if r["hour_utc"] == k])
                            for k in sorted({r["hour_utc"] for r in records})},
            "by_volatility": {k: summarize([r for r in records if r["volatility_band"] == k])
                              for k in sorted({r["volatility_band"] for r in records})},
            "records": records, "scope": "First cheap ask, 5 shares, one-second delayed marketable depth, "
            "fee-inclusive paired quote proxies. No queue, portfolio constraints, settlement P&L or "
            "causal prediction claim. Missing paths censored. No claim of actual execution."}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["overall"]))

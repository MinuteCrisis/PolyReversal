"""Compare predeclared causal rebound entry rules on identical market paths."""
import argparse
import json
import sqlite3
import time
from collections import Counter
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .opportunity_audit import audit_market, first_signal
from .simulator import Config


def confirmed_index(history, config, rebound, lookback=60):
    """First affordable ask that has risen from a recently observed low."""
    if rebound <= 0 or lookback <= 0:
        raise ValueError("Positive rebound and lookback required")
    lows = {"UP": [], "DOWN": []}
    for i, s in enumerate(history):
        if s.end-s.ts < config.min_remaining:
            break
        for side in ("UP", "DOWN"):
            lows[side] = [(ts, p) for ts, p in lows[side] if s.ts-ts <= lookback]
            asks = s.book(side).asks
            if not asks:
                continue
            price = asks[0].price
            if (lows[side] and price <= config.entry and
                    price-min(p for _, p in lows[side]) >= rebound-1e-9):
                return i
            lows[side].append((s.ts, price))
    return None


def compare(history, outcome, config=Config(), rebounds=(.01, .02, .04), max_gap=15):
    history = sorted(history, key=lambda s: s.ts)
    index = first_signal(history, config)
    if index is None:
        return None
    baseline = audit_market(history, outcome, config, max_gap)
    if "pnl" not in baseline:
        return {"status": "censored", "market": history[0].market}
    values = {"baseline": baseline["pnl"]}
    status = {"baseline": baseline["status"]}
    for threshold in rebounds:
        key = str(threshold)
        i = confirmed_index(history, config, threshold)
        if i is None:
            values[key], status[key] = 0.0, "no_confirmation"
            continue
        result = audit_market(history[i:], outcome, config, max_gap)
        if result is None or "pnl" not in result:
            return {"status": "censored", "market": history[0].market}
        values[key], status[key] = result["pnl"], result["status"]
    return {"status": "included", "market": history[0].market, "ts": history[index].ts,
            "coin": history[0].coin, "pnl": values, "outcomes": status}


def summarize(records):
    included = [r for r in records if r["status"] == "included"]
    keys = sorted({k for r in included for k in r["pnl"]})
    result = {}
    for k in keys:
        total = sum(r["pnl"][k] for r in included)
        result[k] = {"net_pnl": total, "per_eligible": total/len(included),
                     "outcomes": dict(Counter(r["outcomes"][k] for r in included))}
    return {"eligible": len(included), "censored": len(records)-len(included), "rules": result}


def run(db_path, hours=6):
    if hours <= 0:
        raise ValueError("Positive hours required")
    now = time.time()
    records = []
    with sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            LEFT JOIN markets m ON m.id=s.market WHERE s.ts>=? AND s.ts<=?
            ORDER BY s.market,s.ts""", (now-hours*3600, now))
        for _, group in groupby(rows, key=lambda r: r[0]):
            group = list(group)
            outcome = group[0][2] if group[0][3] is not None and group[0][3] <= now else None
            record = compare([Snapshot.parse(json.loads(r[1])) for r in group], outcome)
            if record:
                records.append(record)
    return {"as_of": now, "hours": hours, **summarize(records),
            "warning": "Exploratory isolated-market simulation. All rules share eligible paths; "
                       "missing paths are excluded. No portfolio competition or live fills."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/predictor-live.sqlite")
    parser.add_argument("--hours", type=float, default=6)
    parser.add_argument("--output", default="reports/rebound-entry.json")
    args = parser.parse_args()
    report = run(args.db, args.hours)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

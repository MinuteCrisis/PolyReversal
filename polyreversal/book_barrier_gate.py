"""Causal order-book barrier probability research for sequential hedging."""
import argparse
import json
import math
import sqlite3
from itertools import groupby
from pathlib import Path

from .models import Snapshot, fee, max_buy_price, opposite
from .opportunity_audit import first_signal, audit_market
from .sequential_research import passage_probability
from .simulator import Config


def estimate(history, index, side, config=Config(), lookback=60):
    """Estimate a lower-barrier hit probability from trailing opposite asks."""
    current = history[index]
    entry = current.book(side).asks[0].price
    target = max_buy_price(config.pair_target-entry-fee(1, entry, current.fee_rate),
                           current.fee_rate)
    points = [(s.ts, s.book(opposite(side)).asks[0].price)
              for s in history[:index+1] if s.ts >= current.ts-lookback
              and s.book(opposite(side)).asks]
    pairs = [(b[0]-a[0], b[1]-a[1]) for a,b in zip(points, points[1:])
             if 0 < b[0]-a[0] <= 15]
    duration = sum(dt for dt,_ in pairs)
    if len(pairs) < 8 or duration < 15 or not points or points[-1][0] != current.ts or target <= 0:
        return None
    horizon = min(config.max_wait, current.end-current.ts-config.latency)
    if horizon <= 0:
        return 0.0
    distance = points[-1][1]-target
    if distance <= 0:
        return 1.0
    drift = sum(delta for _,delta in pairs)/duration
    variance = sum((delta-drift*dt)**2 for dt,delta in pairs)/duration
    # Shrink drift toward zero, and floor volatility for discrete quotes.
    sigma = max(.0005, math.sqrt(variance))
    drift *= duration/(duration+60)
    scale = sigma*math.sqrt(horizon)
    return passage_probability(distance/scale, -drift*horizon/scale)


def record(history, outcome, max_gap=15, available=None):
    history = sorted(history, key=lambda s: s.ts)
    config = Config()
    i = first_signal(history, config)
    if i is None or outcome not in ("UP", "DOWN"):
        return None
    signal = history[i]
    side = min((signal.book(k).asks[0].price, k) for k in ("UP", "DOWN")
               if signal.book(k).asks and signal.book(k).asks[0].price <= config.entry)[1]
    result = audit_market(history, outcome, config, max_gap)
    if not result or "pnl" not in result:
        return None
    return {"market": signal.market, "start": signal.start, "ts": signal.ts,
            "available": max(signal.end+config.settlement_delay, available or 0),
            "probability": estimate(history, i, side, config), "pnl": result["pnl"]}


def summarize(rows, threshold):
    selected = [r for r in rows if r["probability"] is not None and r["probability"] >= threshold]
    total = sum(r["pnl"] for r in selected)
    return {"eligible": len(rows), "selected": len(selected), "net_pnl": total,
            "net_per_eligible": total/len(rows) if rows else None}


def evaluate(rows):
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 20:
        return {"status": "insufficient_intervals"}
    # The threshold uses only the earlier validation segment.
    cutoff = periods[int(.7*len(periods))]
    validation = [r for r in rows if r["start"] < cutoff and r["available"] <= cutoff]
    test = [r for r in rows if r["start"] >= cutoff]
    if not validation or not test:
        return {"status": "insufficient_settled_blocks"}
    threshold = max((0, .25, .5, .75), key=lambda t: summarize(validation, t)["net_pnl"])
    return {"status": "evaluated", "test_start": cutoff, "threshold": threshold,
            "validation": summarize(validation, threshold), "test": summarize(test, threshold),
            "test_baseline": {"eligible": len(test), "net_pnl": sum(r["pnl"] for r in test)},
            "test_missing_scores": sum(r["probability"] is None for r in test),
            "warning": "Exploratory isolated signals. Threshold selection uses historical outcomes; "
                       "results omit capital competition and missing paths. Brownian assumptions "
                       "can fail for bounded, discrete order-book prices."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--max-gap", type=float, default=15)
    a = p.parse_args()
    records = []
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        cursor = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IS NOT NULL ORDER BY s.market,s.ts""")
        for _, group in groupby(cursor, key=lambda x: x[0]):
            group = list(group)
            r = record([Snapshot.parse(json.loads(x[1])) for x in group], group[0][2], a.max_gap, group[0][3])
            if r:
                records.append(r)
    result = evaluate(records)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

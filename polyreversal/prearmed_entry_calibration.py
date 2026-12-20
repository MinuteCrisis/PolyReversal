"""Chronological first-entry calibration using prearmed paper outcomes."""
import argparse
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .opportunity_audit import first_signal
from .predictor import features, sigmoid
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .sequential_research import fit_grouped
from .simulator import Config

KEYS = ("entry_price", "remaining", "hedge_gap", "hedge_velocity_30s",
        "hedge_bid_fraction", "reference_distance")


def make_record(history, outcome, resolved_at, config=Config(), max_gap=15):
    history = sorted(history, key=lambda s: s.ts)
    i = first_signal(history, config)
    if i is None or outcome not in ("UP", "DOWN") or resolved_at is None:
        return None
    s = history[i]
    tail = history[i:]
    if max([s.end-tail[-1].ts] + [b.ts-a.ts for a, b in zip(tail, tail[1:])]) > max_gap:
        return None
    side = min((s.book(k).asks[0].price, k) for k in ("UP", "DOWN")
               if s.book(k).asks and s.book(k).asks[0].price <= config.entry)[1]
    values = features(history[:i+1], side, config)
    replay = PrearmedHedgeSimulator(config).run(history, {s.market: outcome},
        as_of=max(s.end+config.settlement_delay, resolved_at), resolution_times={s.market: resolved_at})
    pnl = replay["net_profit"]
    return {"market": s.market, "coin": s.coin, "start": s.start, "ts": s.ts,
            "available": max(s.end+config.settlement_delay, resolved_at),
            "features": {k: values[k] for k in KEYS}, "pnl": pnl, "success": pnl > 0}


def predict(model, row):
    return sigmoid(model["bias"] + sum(w*(row["features"][k]-m)/d for k, m, d, w in zip(
        model["schema"], model["means"], model["scales"], model["weights"])))


def score(rows, probabilities, threshold):
    selected = [r for r, p in zip(rows, probabilities) if p >= threshold]
    pnl = sum(r["pnl"] for r in selected)
    return {"eligible": len(rows), "selected": len(selected), "net_pnl": pnl,
            "net_per_eligible": pnl/len(rows) if rows else None,
            "losses": sum(r["pnl"] < 0 for r in selected)}


def evaluate(rows):
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 15:
        return {"status": "insufficient_intervals", "intervals": len(periods)}
    a, b = periods[int(.6*len(periods))], periods[int(.8*len(periods))]
    train = [r for r in rows if r["start"] < a and r["available"] <= a]
    valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if min(len(train), len(valid), len(test)) < 5 or len({r["success"] for r in train}) < 2:
        return {"status": "insufficient_settled_signals", "train": len(train), "validation": len(valid), "test": len(test)}
    model = fit_grouped(train, keys=KEYS)
    vp = [predict(model, r) for r in valid]
    # Include the unfiltered baseline and abstention in the predeclared choices.
    thresholds = (0, .4, .55, .7, .85, 1.01)
    threshold = max(thresholds, key=lambda t: score(valid, vp, t)["net_pnl"])
    tp = [predict(model, r) for r in test]
    return {"status": "evaluated", "validation_start": a, "test_start": b,
            "train": len(train), "validation": len(valid), "threshold": threshold,
            "validation_policy": score(valid, vp, threshold), "test_policy": score(test, tp, threshold),
            "test_baseline": score(test, tp, 0),
            "test_brier": sum((p-int(r["success"]))**2 for p, r in zip(tp, test))/len(test),
            "warning": "Exploratory isolated-market replay with assumed fills. Threshold chosen on validation only. "
                       "Portfolio competition, queue priority and live profitability remain unverified."}


def load_records(db, now, hours, config=Config()):
    rows = []
    cursor = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
        JOIN markets m ON m.id=s.market WHERE s.ts>=? AND s.ts<=? AND m.resolved_at<=?
        AND json_extract(m.payload,'$.start')>=?
        ORDER BY s.market,s.ts""", (now-hours*3600, now, now, now-hours*3600))
    for _, group in groupby(cursor, key=lambda r: r[0]):
        group = list(group)
        record = make_record([Snapshot.parse(json.loads(r[1])) for r in group], group[0][2], group[0][3], config)
        if record:
            rows.append(record)
    return rows


def run(path, hours=24):
    if hours <= 0:
        raise ValueError("Positive hours required")
    now = time.time()
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = load_records(db, now, hours)
    return {"as_of": now, "hours": hours, "records": len(rows), **evaluate(rows)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.hours)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

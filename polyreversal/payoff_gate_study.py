"""Evaluate a shrinkage estimate of net payoff on chronological prearmed signals."""
import argparse
import json
import random
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .prearmed_entry_calibration import load_records


def bucket(row):
    f = row["features"]
    return (int(max(0, f["hedge_gap"])*10), int(f["remaining"] >= 2/3))


def group_key(row, coin=False):
    return repr(("coin", row["coin"], *bucket(row)) if coin else ("bucket", *bucket(row)))


def fit(rows, prior=20):
    if not rows or prior <= 0:
        raise ValueError("Training rows and positive prior required")
    total = sum(r["pnl"] for r in rows)
    groups = defaultdict(lambda: [0, 0.0])
    for r in rows:
        for key in (group_key(r), group_key(r, coin=True)):
            groups[key][0] += 1
            groups[key][1] += r["pnl"]
    return {"mean": total/(len(rows)+prior), "prior": prior, "groups": dict(groups)}


def predict(model, row):
    prior = model["prior"]
    n, total = model["groups"].get(group_key(row), (0, 0))
    mean = (total+prior*model["mean"])/(n+prior)
    n, total = model["groups"].get(group_key(row, coin=True), (0, 0))
    return (total+prior*mean)/(n+prior)


def selected(row, estimate, threshold):
    return threshold is not None and estimate >= threshold


def choose_threshold(model, valid):
    def pnl(t):
        return sum(r["pnl"] for r in valid if selected(r, predict(model, r), t))
    return max((None, 0, .02, .05, .10, -1e300), key=pnl)


def evaluate(rows):
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 15:
        return {"status": "insufficient_intervals"}
    a, b = periods[int(.6*len(periods))], periods[int(.8*len(periods))]
    train = [r for r in rows if r["start"] < a and r["available"] <= a]
    valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if min(len(train), len(valid), len(test)) < 5:
        return {"status": "insufficient_settled_signals"}
    model = fit(train)
    def decisions(segment, threshold):
        return [selected(r, predict(model, r), threshold) for r in segment]
    def pnl(segment, takes):
        return sum(r["pnl"] for r, take in zip(segment, takes) if take)
    # None represents abstention. Select only on the validation segment.
    threshold = choose_threshold(model, valid)
    takes = decisions(test, threshold)
    baseline = sum(r["pnl"] for r in test)
    blocks = defaultdict(float)
    for r, take in zip(test, takes):
        blocks[r["start"]] += 0 if take else -r["pnl"]
    rng = random.Random(7)
    values = list(blocks.values())
    samples = sorted(sum(rng.choices(values, k=len(values))) for _ in range(1000))
    return {"status": "evaluated", "train": len(train), "validation": len(valid),
            "test": len(test), "validation_start": a, "test_start": b,
            "threshold_dollars": "all" if threshold == -1e300 else threshold,
            "selected": sum(takes), "baseline_pnl": baseline, "policy_pnl": pnl(test, takes),
            "delta_pnl": pnl(test, takes)-baseline,
            "interval_bootstrap_delta_95": [samples[24], samples[974]],
            "warning": "Isolated paper signals with assumed fills. Threshold selected on validation. "
                       "The interval bootstrap does not capture regime shifts or portfolio competition."}


def run(path, hours=24, as_of=None):
    if hours <= 0:
        raise ValueError("Positive hours required")
    now = time.time() if as_of is None else as_of
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = load_records(db, now, hours)
    return {"as_of": now, "hours": hours, **evaluate(rows)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--as-of", type=float)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.hours, a.as_of)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

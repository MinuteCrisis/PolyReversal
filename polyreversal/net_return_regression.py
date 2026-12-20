"""Chronological first-signal net-dollar regression research."""
import argparse
import json
from pathlib import Path

import numpy as np

KEYS = ("entry_price", "remaining", "spread", "bid_fraction", "ask_depth",
        "hedge_gap", "hedge_depth", "hedge_momentum", "hedge_z", "hedge_volatility",
        "entry_rsi", "entry_band_z", "entry_trend_efficiency", "reference_distance",
        "reference_missing", "reference_z_remaining", "reference_drift_z",
        "reference_realized_vol", "first_passage_probability", "other_return_15",
        "other_return_60", "side_up")


def matrix(rows):
    return np.array([[r["features"].get(k, 0.0) for k in KEYS] for r in rows], dtype=float)


def fit(rows, penalty):
    x = matrix(rows)
    y = np.array([r["pnl"] for r in rows], dtype=float)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < 1e-9] = 1
    x = (x-mean)/scale
    intercept = float(y.mean())
    weights = np.linalg.solve(x.T@x + penalty*np.eye(x.shape[1]), x.T@(y-intercept))
    return mean, scale, weights, intercept


def predict(model, rows):
    mean, scale, weights, intercept = model
    return ((matrix(rows)-mean)/scale)@weights + intercept


def metrics(rows, predictions, threshold):
    chosen = [r for r, p in zip(rows, predictions) if p >= threshold]
    pnl = sum(r["pnl"] for r in chosen)
    return {"eligible": len(rows), "selected": len(chosen), "net_pnl": pnl,
            "coverage": len(chosen)/len(rows), "net_per_eligible": pnl/len(rows),
            "mse": float(np.mean([(p-r["pnl"])**2 for r,p in zip(rows, predictions)]))}


def evaluate(rows):
    first = {}
    for r in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        first.setdefault(r["market"], r)
    rows = list(first.values())
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 20:
        return {"status": "insufficient_intervals"}
    a, b = periods[int(.6*len(periods))], periods[int(.8*len(periods))]
    train = [r for r in rows if r["start"] < a and r["available"] <= a]
    valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if not all((train, valid, test)):
        return {"status": "insufficient_settled_blocks"}
    choices = []
    for penalty in (1, 10, 100, 1000):
        model = fit(train, penalty)
        pred = predict(model, valid)
        for threshold in (-.1, 0, .05, .1):
            m = metrics(valid, pred, threshold)
            if m["coverage"] >= .5:
                choices.append((m["net_per_eligible"], -m["mse"], penalty, threshold, model, m))
    if not choices:
        return {"status": "no_eligible_validation_policy"}
    _, _, penalty, threshold, model, validation = max(choices, key=lambda x: x[:2])
    pred = predict(model, test)
    constant = np.full(len(test), model[3])
    baseline = metrics(test, constant, float("-inf"))
    return {"status": "evaluated", "cutoffs": [a,b], "train": len(train), "validation": validation,
            "penalty": penalty, "threshold": threshold, "test_policy": metrics(test, pred, threshold),
            "test_constant_policy": metrics(test, constant, threshold),
            "test_constant_and_take_all": baseline,
            "warning": "First signal per market, including unfilled zero P&L. Isolated trade "
            "labels omit portfolio capital competition. Validation selects the threshold; "
            "reused historical data is exploratory."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(line) for line in Path(a.cache).read_text(encoding="utf-8").splitlines() if line]
    report = evaluate(rows)
    Path(a.output).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

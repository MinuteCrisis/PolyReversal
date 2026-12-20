"""Chronological loss-probability gate research on first-entry signals."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

KEYS = ("entry_price", "remaining", "spread", "bid_fraction", "ask_depth",
        "hedge_gap", "hedge_depth", "hedge_momentum", "hedge_z",
        "hedge_volatility", "side_change_30", "hedge_change_90",
        "side_path_efficiency", "reference_distance", "reference_available",
        "reference_z_remaining", "reference_drift_z", "first_passage_probability")


def matrix(rows):
    x = np.array([[r["features"].get(k, 0.0) for k in KEYS] for r in rows], dtype=float)
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite features")
    return x


def fit(rows, penalty=10):
    x = matrix(rows)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < 1e-9] = 1
    x = np.column_stack((np.ones(len(x)), (x-mean)/scale))
    y = np.array([r["pnl"] < 0 for r in rows], dtype=float)
    w = np.zeros(x.shape[1])
    regularizer = np.eye(len(w))*penalty
    regularizer[0, 0] = 1e-4
    for _ in range(40):
        p = 1/(1+np.exp(-np.clip(x@w, -35, 35)))
        h = x.T@((p*(1-p))[:, None]*x)+regularizer
        step = np.linalg.solve(h, x.T@(p-y)+regularizer@w)
        w -= step
        if np.linalg.norm(step) < 1e-7:
            break
    return mean, scale, w


def predict(model, rows):
    mean, scale, w = model
    x = np.column_stack((np.ones(len(rows)), (matrix(rows)-mean)/scale))
    return 1/(1+np.exp(-np.clip(x@w, -35, 35)))


def metrics(rows, probabilities, threshold):
    selected = [r for r,p in zip(rows, probabilities) if p <= threshold]
    pnl = sum(r["pnl"] for r in selected)
    return {"eligible": len(rows), "selected": len(selected), "net_pnl": pnl,
            "net_per_eligible": pnl/len(rows), "losses": sum(r["pnl"] < 0 for r in selected),
            "brier": float(np.mean([(p-int(r["pnl"] < 0))**2
                                    for r,p in zip(rows, probabilities)]))}


def daily_delta(rows, probabilities, threshold, draws=2000):
    """Paired UTC-day block bootstrap of policy minus take-all P&L."""
    blocks = defaultdict(float)
    for row, probability in zip(rows, probabilities):
        blocks[int(row["ts"] // 86400)] += 0 if probability <= threshold else -row["pnl"]
    values = np.array(list(blocks.values()), dtype=float)
    if len(values) < 2:
        return {"days": len(values), "interval": None}
    rng = np.random.default_rng(42)
    totals = rng.choice(values, size=(draws, len(values)), replace=True).sum(axis=1)
    return {"days": len(values), "observed_delta": float(values.sum()),
            "interval": [float(x) for x in np.quantile(totals, [.025, .975])],
            "warning": "Descriptive day-block interval; days may be dependent."}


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
    validation = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if not all((train, validation, test)):
        return {"status": "insufficient_settled_blocks"}
    choices = []
    for penalty in (10, 100):
        model = fit(train, penalty)
        pred = predict(model, validation)
        for threshold in (.15, .25, .35, .5, .75, 1.0):
            m = metrics(validation, pred, threshold)
            if m["selected"] >= max(1, len(validation)//10):
                choices.append((m["net_per_eligible"], penalty, threshold, model, m))
    if not choices:
        return {"status": "no_validation_candidate"}
    _, penalty, threshold, model, validation_metrics = max(choices, key=lambda c: c[0])
    pred = predict(model, test)
    constant = np.full(len(test), sum(r["pnl"] < 0 for r in train)/len(train))
    return {"status": "evaluated", "cutoffs": [a,b], "train": len(train),
            "penalty": penalty, "threshold": threshold, "validation": validation_metrics,
            "test_policy": metrics(test, pred, threshold),
            "test_delta_day_bootstrap": daily_delta(test, pred, threshold),
            "test_take_all": metrics(test, pred, 1),
            "test_constant_take_all": metrics(test, constant, 1),
            "warning": "Isolated first-signal P&L includes unfilled signals. "
                       "Repeated historical research is exploratory and excludes capital competition."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(s) for s in Path(a.cache).read_text(encoding="utf-8").splitlines() if s]
    report = evaluate(rows)
    Path(a.output).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

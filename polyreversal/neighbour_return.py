"""Chronological nearest-neighbour net-return research on signal caches."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

KEYS = ("entry_price", "remaining", "spread", "hedge_gap", "hedge_depth",
        "hedge_momentum", "hedge_volatility", "side_path_efficiency",
        "reference_missing", "first_passage_probability")


def vector(row):
    features = row["features"]
    values = [float(features[k]) for k in KEYS]
    if not all(math.isfinite(v) for v in values):
        raise ValueError("Nonfinite features")
    return values


class Neighbours:
    def __init__(self, rows):
        if not rows:
            raise ValueError("Training signals required")
        x = np.array([vector(r) for r in rows], dtype=float)
        self.center = np.median(x, axis=0)
        self.scale = np.percentile(x, 75, axis=0)-np.percentile(x, 25, axis=0)
        self.scale = np.maximum(self.scale, 1e-6)
        self.x = (x-self.center)/self.scale
        self.coins = np.array([r["coin"] for r in rows])
        self.y = np.array([r["pnl"] for r in rows], dtype=float)
        if not np.isfinite(self.y).all():
            raise ValueError("Nonfinite returns")

    def estimate(self, row, k):
        if k < 2:
            raise ValueError("At least two neighbours required")
        x = (np.array(vector(row))-self.center)/self.scale
        distance = np.mean((self.x-x)**2, axis=1) + (self.coins != row["coin"])*.25
        n = min(k, len(distance))
        ids = np.argpartition(distance, n-1)[:n]
        d = distance[ids]
        weights = np.exp(-.5*(d-d.min()))
        effective = float(weights.sum()**2/(weights@weights))
        # Shrink small local samples toward the training mean.
        mean = float((weights@self.y[ids]+20*self.y.mean())/(weights.sum()+20))
        variance = float(weights@((self.y[ids]-mean)**2)/weights.sum())
        return mean, math.sqrt(variance/max(1, effective)), effective, float(d.min())


def score(model, rows, k, z):
    selected = []
    for row in rows:
        mean, error, effective, distance = model.estimate(row, k)
        selected.append(effective >= 10 and distance <= 4 and mean-z*error > 0)
    return summarize(rows, selected)


def summarize(rows, selected):
    pnl = sum(r["pnl"] for r, take in zip(rows, selected) if take)
    return {"eligible": len(rows), "selected": sum(selected), "net_pnl": pnl,
            "per_eligible": pnl/len(rows) if rows else None,
            "baseline_pnl": sum(r["pnl"] for r in rows)}


def evaluate(rows):
    first = {}
    for row in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        if row["available"] <= row["ts"]:
            raise ValueError("Labels must be available after the signal")
        first.setdefault(row["market"], row)
    distinct = len(first)
    valid_rows = []
    for row in first.values():
        try:
            vector(row)
            if not math.isfinite(float(row["pnl"])):
                raise ValueError("Nonfinite return")
        except (KeyError, TypeError, ValueError):
            continue
        valid_rows.append(row)
    quality = {"input_rows": len(rows), "duplicate_market_rows": len(rows)-distinct,
               "invalid_first_signals": distinct-len(valid_rows)}
    rows = valid_rows
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 20:
        return {"status": "insufficient_intervals", "signals": len(rows), "quality": quality}
    a, b = periods[int(.6*len(periods))], periods[int(.8*len(periods))]
    train = [r for r in rows if r["start"] < a and r["available"] <= a]
    valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    refit = [r for r in rows if r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if not train or not valid or not test:
        return {"status": "insufficient_settled_blocks", "cutoffs": [a, b], "quality": quality}
    model = Neighbours(train)
    candidates = [(score(model, valid, k, z), k, z)
                  for k in (30, 100) for z in (0, 1)]
    validation, k, z = max(candidates, key=lambda item: item[0]["per_eligible"])
    candidate_test = score(Neighbours(refit), test, k, z)
    if validation["net_pnl"] <= 0:
        policy = {"mode": "abstain"}
        result = summarize(test, [False]*len(test))
    elif validation["net_pnl"] <= validation["baseline_pnl"]:
        policy = {"mode": "take_all"}
        result = summarize(test, [True]*len(test))
    else:
        policy = {"mode": "neighbours", "k": k, "z": z}
        result = candidate_test
    return {"status": "evaluated", "cutoffs": [a, b], "train": len(train), "quality": quality,
            "validation": validation, "candidate_parameters": {"k": k, "z": z},
            "policy": policy, "test": result, "candidate_test": candidate_test,
            "warning": "Exploratory isolated signals with delayed labels. "
                       "Capital competition, queue position and repeated research limit inference."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(line) for line in Path(a.cache).read_text(encoding="utf-8").splitlines()
            if line.strip()]
    result = evaluate(rows)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

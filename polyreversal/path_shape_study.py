"""Chronological comparison of price-path shape and static book features."""
import argparse
import json
import math
from pathlib import Path

from .sequential_research import fit_grouped

BOOK = ("entry_price", "remaining", "spread", "hedge_gap", "hedge_depth")
SHAPE = BOOK + ("side_path_efficiency", "hedge_path_efficiency", "side_rebound",
                "hedge_retrace", "seconds_since_low", "hedge_crossings")


def predict(model, row):
    z = model["bias"] + sum(w*(row["features"][k]-m)/s for k,m,s,w in
        zip(model["schema"], model["means"], model["scales"], model["weights"]))
    return 1/(1+math.exp(-max(-50, min(50, z))))


def evaluate(rows):
    first = {}
    for row in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        first.setdefault(row["market"], row)
    rows = list(first.values())
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 10:
        return {"status": "insufficient_intervals"}
    cutoff = periods[int(len(periods)*.7)]
    train = [r for r in rows if r["start"] < cutoff and r["available"] <= cutoff]
    test = [r for r in rows if r["start"] >= cutoff]
    if not train or not test or len({r["success"] for r in train}) < 2:
        return {"status": "insufficient_labels"}
    results = {}
    for name, keys in (("book", BOOK), ("path_shape", SHAPE)):
        model = fit_grouped(train, penalty=.2, steps=250, keys=keys)
        probs = [predict(model, r) for r in test]
        selected = [r for r,p in zip(test, probs) if p >= .5]
        results[name] = {
            "brier": sum((p-int(r["success"]))**2 for p,r in zip(probs,test))/len(test),
            "selected": len(selected), "pnl": sum(r["pnl"] for r in selected),
            "pnl_per_eligible": sum(r["pnl"] for r in selected)/len(test)}
    return {"status": "evaluated", "cutoff": cutoff, "train": len(train),
            "test": len(test), "baseline_pnl": sum(r["pnl"] for r in test),
            "models": results, "warning": "Fixed .5 threshold, first signal only. "
            "Fee-adjusted cached simulated labels; shared capital and live fills are unverified. "
            "Reused historical holdout is exploratory."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(s) for s in Path(a.cache).read_text(encoding="utf-8").splitlines() if s]
    result = evaluate(rows)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

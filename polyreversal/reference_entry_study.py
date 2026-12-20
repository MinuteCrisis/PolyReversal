"""Chronological test of reference-price agreement at the first entry signal."""
import argparse
import json
from collections import defaultdict
from pathlib import Path


def first_signals(rows):
    first = {}
    for row in sorted(rows, key=lambda r: r["ts"]):
        first.setdefault(row["market"], row)
    return list(first.values())


def agrees(row):
    f = row["features"]
    if not f.get("reference_available"):
        return False
    # Reference drift is expressed in UP coordinates. Convert to entry-side coordinates.
    direction = 1 if f.get("side_up") else -1
    return (direction*f.get("reference_z_remaining", 0) > 0
            and direction*f.get("reference_drift_z", 0) >= 0)


def summarize(rows):
    n = len(rows)
    return {"signals": n, "fills": sum(bool(r["filled"]) for r in rows),
            "pnl": sum(r["pnl"] for r in rows)}


def evaluate(rows):
    rows = first_signals(rows)
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 10:
        return {"status": "insufficient_intervals"}
    cutoff = periods[int(.7*len(periods))]
    test = [r for r in rows if r["start"] >= cutoff]
    eligible = [r for r in test if agrees(r)]
    return {"status": "exploratory", "cutoff": cutoff, "baseline": summarize(test),
            "reference_agreement": summarize(eligible),
            "warning": "Fixed first-signal filter on cached simulated trades. Abstentions earn zero. "
                       "No retraining, shared capital or independent confirmation."}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    args = p.parse_args()
    rows = [json.loads(line) for line in Path(args.cache).read_text(encoding="utf-8").splitlines() if line.strip()]
    print(json.dumps(evaluate(rows), indent=2))

"""Causal shrinkage estimates of net dollar return per eligible signal."""
import argparse
import json
from collections import defaultdict
from pathlib import Path


def bucket(row):
    f = row["features"]
    return (row["coin"], int(f["remaining"]*4), int(f["entry_price"]*10))


def evaluate(rows, prior=15, threshold=0):
    if prior <= 0:
        raise ValueError("Prior must be positive")
    ordered = sorted(rows, key=lambda r: (r["ts"], r["market"]))
    first = {}
    for r in ordered:
        first.setdefault(r["market"], r)
    rows = list(first.values())
    # Only outcomes already available at the decision time enter the estimator.
    pending = sorted(rows, key=lambda r: r["available"])
    stats = defaultdict(lambda: [0, 0.0])
    total_n = total_pnl = 0
    cursor = selected = 0
    pnl = baseline = 0.0
    decisions = []
    for r in rows:
        while cursor < len(pending) and pending[cursor]["available"] <= r["ts"]:
            past = pending[cursor]
            if past["ts"] >= r["ts"]:
                raise ValueError("Outcome availability must follow signal time")
            n, value = stats[bucket(past)]
            stats[bucket(past)] = [n+1, value+past["pnl"]]
            total_n += 1
            total_pnl += past["pnl"]
            cursor += 1
        n, value = stats[bucket(r)]
        global_mean = total_pnl/total_n if total_n else 0
        estimate = (value+prior*global_mean)/(n+prior)
        take = total_n >= prior and estimate > threshold
        selected += int(take)
        pnl += r["pnl"] if take else 0
        baseline += r["pnl"]
        decisions.append({"market": r["market"], "ts": r["ts"], "estimate": estimate,
                          "take": take, "settled_training_signals": total_n})
    count = len(rows)
    return {"signals": count, "selected": selected, "net_pnl": pnl,
            "baseline_pnl": baseline, "pnl_per_eligible": pnl/count if count else None,
            "baseline_per_eligible": baseline/count if count else None,
            "decisions": decisions,
            "warning": "Isolated signal counterfactuals omit portfolio capital competition. "
                       "Policy abstains during warmup. Use fresh forward portfolio validation."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, help="Opportunity JSONL cache")
    p.add_argument("--output", required=True)
    p.add_argument("--prior", type=int, default=15)
    a = p.parse_args()
    with open(a.cache, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    report = evaluate(rows, a.prior)
    Path(a.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print({k:v for k,v in report.items() if k != "decisions"})


if __name__ == "__main__":
    main()

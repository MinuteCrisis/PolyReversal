"""Causal, conservative loss-risk gate for first-entry research."""
import argparse
import json
import math
from pathlib import Path


def group(row):
    f = row["features"]
    p = max(0.0, min(1.0, f.get("first_passage_probability", 0.0)))
    return (min(3, int(p * 4)), int(f["hedge_gap"] > .2),
            int(f.get("reference_available", 0) > 0))


def wilson_upper(losses, n, z=1.645):
    if not n:
        return 1.0
    p = losses/n
    return (p+z*z/(2*n)+z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)


def evaluate(rows, minimum=30, max_loss=.20):
    if minimum < 1 or not 0 < max_loss < 1:
        raise ValueError("Invalid risk thresholds")
    first = {}
    for r in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        first.setdefault(r["market"], r)
    ordered = list(first.values())
    pending = sorted(ordered, key=lambda r: r["available"])
    stats = {}
    cursor = selected = losses = 0
    pnl = baseline = 0.0
    decisions = []
    for r in ordered:
        if r["available"] <= r["ts"]:
            raise ValueError("Outcome must become available after entry")
        while cursor < len(pending) and pending[cursor]["available"] <= r["ts"]:
            past = pending[cursor]
            key = group(past)
            n, loss, total = stats.get(key, (0, 0, 0.0))
            stats[key] = (n+1, loss+int(past["pnl"] < 0), total+past["pnl"])
            cursor += 1
        n, loss, total = stats.get(group(r), (0, 0, 0.0))
        upper = wilson_upper(loss, n)
        take = n >= minimum and upper <= max_loss and total > 0
        selected += int(take)
        losses += int(take and r["pnl"] < 0)
        pnl += r["pnl"] if take else 0
        baseline += r["pnl"]
        decisions.append({"market": r["market"], "ts": r["ts"], "take": take,
                          "settled_bucket_count": n, "loss_upper": upper})
    return {"eligible": len(ordered), "selected": selected, "selected_losses": losses,
            "net_pnl": pnl, "baseline_pnl": baseline,
            "net_per_eligible": pnl/len(ordered) if ordered else None,
            "decisions": decisions,
            "warning": "Exploratory isolated signals; correlated observations and bucket selection "
                       "limit confidence. No guarantee of future returns."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(s) for s in Path(a.cache).read_text(encoding="utf-8").splitlines() if s]
    result = evaluate(rows)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k != "decisions"}, indent=2))


if __name__ == "__main__":
    main()

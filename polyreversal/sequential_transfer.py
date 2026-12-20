"""Freeze a historical sequential policy and evaluate it on recorded live books."""
import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from .sequential_research import fit_grouped, outcomes, probability, select


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def baseline(rows):
    return outcomes(rows, select(rows, [1]*len(rows), 0))


def choose_policy(rows):
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 20:
        return None, {"status": "insufficient_history"}
    cutoff = periods[int(.7*len(periods))]
    train = [r for r in rows if r["start"] < cutoff and r["available"] <= cutoff]
    valid = [r for r in rows if r["start"] >= cutoff]
    if len({r["success"] for r in train}) < 2:
        return None, {"status": "insufficient_training_labels"}
    base = baseline(valid)
    choices = []
    for penalty in (.05, .2, 1.0):
        model = fit_grouped(train, penalty)
        probs = [probability(model, r["features"]) for r in valid]
        for threshold in (.2, .3, .4, .5, .6, .7, .8):
            result = outcomes(valid, select(valid, probs, threshold))
            if (result["selected"] >= 5 and result["coverage"] >= .5
                    and result["precision"] > base["precision"]
                    and result["net_pnl_per_eligible_market"] >= base["net_pnl_per_eligible_market"]):
                choices.append((result["precision"], result["coverage"], model, threshold, result, penalty))
    if not choices:
        return None, {"status": "no_policy_passed_validation", "baseline": base}
    _, _, model, threshold, result, penalty = max(choices, key=lambda x: (x[0], x[1]))
    return {"model": model, "threshold": threshold}, {
        "status": "selected", "cutoff": cutoff, "penalty": penalty,
        "threshold": threshold, "validation": result, "baseline": base}


def compare(rows, policy, repetitions=1000):
    probs = [probability(policy["model"], r["features"]) for r in rows]
    return compare_scores(rows, probs, policy["threshold"], repetitions)


def compare_scores(rows, probs, threshold, repetitions=1000):
    chosen = select(rows, probs, threshold)
    base = baseline(rows)
    result = outcomes(rows, chosen)
    if not rows:
        return {"status": "no_evaluation_rows"}
    # Resample whole 15-minute intervals to preserve within-interval dependence.
    groups = defaultdict(list)
    for r in rows:
        groups[r["start"]].append(r)
    chosen_keys = {(r["market"], r["ts"]) for r in chosen}
    first = select(rows, [1]*len(rows), 0)
    first_keys = {(r["market"], r["ts"]) for r in first}
    blocks = list(groups.values())
    rng = random.Random(42)
    precision_diffs, pnl_diffs = [], []
    for _ in range(repetitions):
        sample = [r for block in rng.choices(blocks, k=len(blocks)) for r in block]
        selected = [r for r in sample if (r["market"], r["ts"]) in chosen_keys]
        baseline_rows = [r for r in sample if (r["market"], r["ts"]) in first_keys]
        if selected and baseline_rows:
            precision_diffs.append(sum(r["success"] for r in selected)/len(selected)
                                   - sum(r["success"] for r in baseline_rows)/len(baseline_rows))
            pnl_diffs.append((sum(r["pnl"] for r in selected)
                              - sum(r["pnl"] for r in baseline_rows))/len(baseline_rows))
    def interval(values):
        values.sort()
        return [values[int(.025*(len(values)-1))], values[int(.975*(len(values)-1))]] if values else None
    return {"intervals": len(blocks), "baseline": base, "policy": result,
            "precision_delta_bootstrap_95": interval(precision_diffs),
            "pnl_per_market_delta_bootstrap_95": interval(pnl_diffs)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--history", required=True)
    p.add_argument("--evaluation", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    policy, selection = choose_policy(read_rows(args.history))
    result = {"historical_selection": selection}
    if policy:
        result["evaluation"] = compare(read_rows(args.evaluation), policy)
    result["warning"] = ("Exploratory transfer from reconstructed historical books to recorded books. "
                         "Different data sources and simulated fills limit inference.")
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

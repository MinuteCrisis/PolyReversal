"""Select sequential models on past recorded markets, test on later intervals."""
import argparse
import json
from collections import Counter
from pathlib import Path

from .sequential_research import FAMILIES, fit_grouped, outcomes, probability, select
from .sequential_transfer import baseline, compare, read_rows


def grouped_brier(rows, probs):
    counts = Counter(r["market"] for r in rows)
    weights = [1/counts[r["market"]] for r in rows]
    return sum(w*(p-int(r["success"]))**2 for w,p,r in zip(weights, probs, rows))/sum(weights)


def evaluate(rows, train_size=6, validation_size=3, test_size=3):
    periods = sorted({r["start"] for r in rows})
    folds = []
    for i in range(train_size+validation_size, len(periods)-test_size+1, test_size):
        a, b = periods[i-validation_size], periods[i]
        end = periods[i+test_size] if i+test_size < len(periods) else float("inf")
        train = [r for r in rows if r["start"] < a and r["available"] <= a]
        valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
        test = [r for r in rows if b <= r["start"] < end]
        if min(len({r["market"] for r in part}) for part in (train, valid, test)) < 5:
            continue
        if len({r["success"] for r in train}) < 2:
            continue
        models = []
        for family, keys in FAMILIES.items():
            for penalty in (.2, 1.0):
                model = fit_grouped(train, penalty, keys=keys)
                probs = [probability(model, r["features"]) for r in valid]
                models.append((grouped_brier(valid, probs), family, penalty, model, probs))
        loss, family, penalty, model, probs = min(models, key=lambda x: x[0])
        base = baseline(valid)
        choices = []
        for threshold in (.2, .3, .4, .5, .6, .7, .8):
            result = outcomes(valid, select(valid, probs, threshold))
            if (result["selected"] >= 5 and result["coverage"] >= .5
                    and result["precision"] > base["precision"]
                    and result["net_pnl_per_eligible_market"] >= base["net_pnl_per_eligible_market"]):
                choices.append((result["precision"], result["coverage"], threshold, result))
        test_probs = [probability(model, r["features"]) for r in test]
        counts = Counter(r["market"] for r in train)
        rate = sum(int(r["success"])/counts[r["market"]] for r in train)/len(counts)
        fold = {"test_start": b, "family": family, "penalty": penalty,
                "train_markets": len({r["market"] for r in train}),
                "validation_brier": loss, "test_brier": grouped_brier(test, test_probs),
                "test_constant_brier": grouped_brier(test, [rate]*len(test)),
                "test_raw_passage_brier": grouped_brier(
                    test, [r["features"]["first_passage_probability"] for r in test]),
                "baseline": baseline(test), "selected_policy": bool(choices)}
        if choices:
            _, _, threshold, validation = max(choices)
            fold.update(threshold=threshold, validation=validation,
                        comparison=compare(test, {"model": model, "threshold": threshold}))
        folds.append(fold)
    return {"folds": folds, "warning": "Exploratory recorded-book evaluation. "
            "Small, correlated samples and simulated fills limit conclusions."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--train-intervals", type=int, default=6)
    p.add_argument("--validation-intervals", type=int, default=3)
    p.add_argument("--test-intervals", type=int, default=3)
    args = p.parse_args()
    if min(args.train_intervals, args.validation_intervals, args.test_intervals) < 1:
        p.error("Fold sizes must be positive")
    result = evaluate(read_rows(args.cache), args.train_intervals,
                      args.validation_intervals, args.test_intervals)
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

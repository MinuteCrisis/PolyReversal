"""Evaluate a fixed chronological split of the larger recorded-book archive."""
import argparse
import json
from pathlib import Path

from .sequential_live_eval import grouped_brier
from .sequential_research import FAMILIES, fit_grouped, outcomes, probability, select
from .sequential_transfer import baseline, compare, read_rows


def evaluate(rows):
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 40:
        return {"status": "insufficient_intervals"}
    a, b = periods[len(periods)//2], periods[3*len(periods)//4]
    train = [r for r in rows if r["start"] < a and r["available"] <= a]
    valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if not all((train, valid, test)) or len({r["success"] for r in train}) < 2:
        return {"status": "insufficient_settled_labels"}
    models = []
    for family in ("book", "all"):
        for penalty in (.2, 1.0):
            model = fit_grouped(train, penalty, steps=200, keys=FAMILIES[family])
            probs = [probability(model, r["features"]) for r in valid]
            models.append((grouped_brier(valid, probs), family, penalty, model, probs))
    loss, family, penalty, model, probs = min(models, key=lambda x: x[0])
    base = baseline(valid)
    choices = []
    for threshold in (.2, .3, .4, .5, .6, .7, .8):
        result = outcomes(valid, select(valid, probs, threshold))
        if (result["coverage"] >= .5 and result["precision"] > base["precision"]
                and result["net_pnl_per_eligible_market"] >= base["net_pnl_per_eligible_market"]):
            choices.append((result["precision"], result["coverage"], threshold, result))
    tp = [probability(model, r["features"]) for r in test]
    rate = sum(r["success"] for r in train)/len(train)
    report = {"status": "evaluated", "validation_start": a, "test_start": b,
              "train_markets": len({r["market"] for r in train}),
              "validation_markets": len({r["market"] for r in valid}),
              "test_markets": len({r["market"] for r in test}),
              "family": family, "penalty": penalty, "validation_brier": loss,
              "test_brier": grouped_brier(test, tp),
              "test_constant_brier": grouped_brier(test, [rate]*len(test)),
              "baseline": baseline(test), "selected_policy": bool(choices),
              "warning": "Archive coverage is incomplete and top-of-book fills are simulated."}
    if choices:
        _, _, threshold, result = max(choices, key=lambda x: (x[0], x[1]))
        report.update(threshold=threshold, validation=result,
                      comparison=compare(test, {"model": model, "threshold": threshold}))
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    report = evaluate(read_rows(args.cache))
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

"""Fit expected net P&L directly on chronological candidate records."""
import argparse
import json
from collections import Counter
from pathlib import Path

from .sequential_research import FAMILIES, outcomes, select, value
from .sequential_transfer import baseline, compare_scores, read_rows
from .tree_export import export_hist, predict_hist_raw


def evaluate(rows, artifact_path=None):
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingRegressor
    from threadpoolctl import threadpool_limits

    periods = sorted({r["start"] for r in rows})
    if len(periods) < 40:
        return {"status": "insufficient_intervals"}
    a, b = periods[len(periods)//2], periods[3*len(periods)//4]
    train = [r for r in rows if r["start"] < a and r["available"] <= a]
    valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if not all((train, valid, test)):
        return {"status": "insufficient_settled_labels"}
    keys = FAMILIES["all"]
    def matrix(part):
        return np.array([[value(r["features"], k) for k in keys] for r in part], dtype=float)
    counts = Counter(r["market"] for r in train)
    weights = np.array([1/counts[r["market"]] for r in train])
    y = np.array([r["pnl"] for r in train])
    models = []
    with threadpool_limits(limits=2):
        for leaves in (3, 7):
            model = HistGradientBoostingRegressor(max_iter=120, max_leaf_nodes=leaves,
                min_samples_leaf=40, l2_regularization=10, learning_rate=.05,
                early_stopping=False, random_state=42)
            model.fit(matrix(train), y, sample_weight=weights)
            pred = model.predict(matrix(valid))
            count = Counter(r["market"] for r in valid)
            mse = sum((p-r["pnl"])**2/count[r["market"]] for p,r in zip(pred, valid))/len(count)
            models.append((mse, leaves, model, pred))
        mse, leaves, model, pred = min(models, key=lambda x: x[0])
        test_scores = model.predict(matrix(test)).tolist()
    base = baseline(valid)
    choices = []
    for threshold in (-.1, 0, .025, .05, .1, .2, .3):
        result = outcomes(valid, select(valid, pred, threshold))
        if result["coverage"] >= .2 and result["selected"] >= 20:
            choices.append((result["net_pnl_per_eligible_market"], threshold, result))
    if not choices:
        return {"status": "no_validation_candidates", "baseline": base}
    _, threshold, validation = max(choices, key=lambda x: x[0])
    passed = (validation["net_pnl_per_eligible_market"] > 0 and
              validation["net_pnl_per_eligible_market"] > base["net_pnl_per_eligible_market"])
    report = {"status": "exploratory", "leaves": leaves, "validation_mse": mse,
              "threshold_dollars": threshold, "validation": validation,
              "validation_baseline": base, "passed_validation": passed,
              "test": compare_scores(test, test_scores, threshold),
              "warning": "Repeated archive research. Independent forward validation is required."}
    if artifact_path and passed:
        ensemble = export_hist(model)
        # Check the portable implementation against the training library.
        for row, score in zip(matrix(test)[:20], test_scores[:20]):
            if abs(predict_hist_raw(ensemble, row)-score) > 1e-8:
                raise ValueError("Portable model differs from fitted model")
        artifact = {"model": {"kind": "hist_ev", "schema": list(keys), "ensemble": ensemble},
                    "threshold": threshold, "mode": "research_shadow_only",
                    "settings": {"stride": 60, "max_age": 15, "max_gap": 60, "cross_asset": False}}
        with Path(artifact_path).open("x", encoding="utf-8") as f:
            json.dump(artifact, f, allow_nan=False)
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--artifact")
    args = p.parse_args()
    result = evaluate(read_rows(args.cache), args.artifact)
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

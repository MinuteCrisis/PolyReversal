"""Compare nonlinear models on the fixed chronological archive split."""
import argparse
import json
from collections import Counter
from pathlib import Path

from .sequential_live_eval import grouped_brier
from .sequential_research import FAMILIES, outcomes, select, value
from .sequential_transfer import baseline, compare_scores, read_rows


def evaluate(rows, artifact=None):
    import numpy as np
    from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
    from threadpoolctl import threadpool_limits

    periods = sorted({r["start"] for r in rows})
    if len(periods) < 40:
        return {"status": "insufficient_intervals"}
    a, b = periods[len(periods)//2], periods[3*len(periods)//4]
    train = [r for r in rows if r["start"] < a and r["available"] <= a]
    valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if not all((train, valid, test)) or len({r["success"] for r in train}) < 2:
        return {"status": "insufficient_settled_labels"}
    counts = Counter(r["market"] for r in train)
    weights = np.array([1/counts[r["market"]] for r in train])
    labels = np.array([int(r["success"]) for r in train])
    keys = FAMILIES["all"]
    def matrix(part):
        return np.array([[value(r["features"], k) for k in keys] for r in part], dtype=float)
    x, v, t = matrix(train), matrix(valid), matrix(test)
    models = [
        ("hist_small", HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=5,
            min_samples_leaf=40, l2_regularization=5, learning_rate=.05,
            early_stopping=False, random_state=42)),
        ("hist_medium", HistGradientBoostingClassifier(max_iter=150, max_leaf_nodes=9,
            min_samples_leaf=40, l2_regularization=10, learning_rate=.05,
            early_stopping=False, random_state=42)),
        ("extra_trees", ExtraTreesClassifier(n_estimators=200, max_depth=7,
            min_samples_leaf=25, max_features=.8, random_state=42, n_jobs=2)),
    ]
    fitted = []
    with threadpool_limits(limits=2):
        for name, model in models:
            model.fit(x, labels, sample_weight=weights)
            probs = model.predict_proba(v)[:, 1].tolist()
            fitted.append((grouped_brier(valid, probs), name, model, probs))
        loss, name, model, probs = min(fitted, key=lambda item: item[0])
        test_probs = model.predict_proba(t)[:, 1].tolist()
    base = baseline(valid)
    choices = []
    for threshold in (.2, .3, .4, .5, .6, .7, .8):
        result = outcomes(valid, select(valid, probs, threshold))
        if (result["coverage"] >= .5 and result["precision"] > base["precision"]
                and result["net_pnl_per_eligible_market"] >= base["net_pnl_per_eligible_market"]):
            choices.append((result["precision"], result["coverage"], threshold, result))
    report = {"status": "evaluated", "family": name,
              "validation_brier_by_model": {n: score for score,n,_,_ in fitted},
              "validation_brier": loss, "test_brier": grouped_brier(test, test_probs),
              "baseline": baseline(test), "selected_policy": bool(choices),
              "warning": "Exploratory archive split. Repeated research on this archive requires fresh validation."}
    if choices:
        _, _, threshold, validation = max(choices, key=lambda item: (item[0], item[1]))
        report.update(threshold=threshold, validation=validation,
                      comparison=compare_scores(test, test_probs, threshold))
        if artifact:
            import joblib
            joblib.dump({"model": model, "features": list(keys), "threshold": threshold,
                         "mode": "research_shadow_only", "family": name}, artifact)
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--artifact")
    args = p.parse_args()
    report = evaluate(read_rows(args.cache), args.artifact)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

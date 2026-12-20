"""Compare direct and conditional reversal classifiers on chronological books."""
import argparse
import json
from collections import Counter
from pathlib import Path

from .sequential_research import FAMILIES, outcomes, select, value
from .sequential_transfer import baseline, compare_scores, read_rows


def threshold_for_coverage(rows, scores, coverage=.6):
    maxima = {}
    for r,p in zip(rows, scores):
        maxima[r["market"]] = max(maxima.get(r["market"], 0), p)
    ranked = sorted(maxima.values(), reverse=True)
    return ranked[max(0, min(len(ranked)-1, int(coverage*len(ranked))-1))]


def describe(rows, scores, threshold):
    selected = select(rows, scores, threshold)
    result = outcomes(rows, selected)
    result["quote_reversal_precision"] = (sum(r["quote_reversal"] for r in selected)/len(selected)
                                          if selected else None)
    result["filled"] = sum(r["filled"] for r in selected)
    return result


def evaluate(rows):
    import numpy as np
    from sklearn.ensemble import HistGradientBoostingClassifier
    from threadpoolctl import threadpool_limits
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 40 or any("quote_reversal" not in r for r in rows):
        return {"status": "insufficient_labeled_intervals"}
    a, b = periods[len(periods)//2], periods[3*len(periods)//4]
    train = [r for r in rows if r["start"] < a and r["available"] <= a]
    valid = [r for r in rows if a <= r["start"] < b and r["available"] <= b]
    test = [r for r in rows if r["start"] >= b]
    if not all((train, valid, test)):
        return {"status": "insufficient_settled_labels"}
    keys = FAMILIES["all"]
    def matrix(part):
        return np.array([[value(r["features"], k) for k in keys] for r in part], dtype=float)
    def fit(part, label):
        counts = Counter(r["market"] for r in part)
        y = np.array([int(r[label]) for r in part])
        if len(set(y)) < 2:
            return None
        model = HistGradientBoostingClassifier(max_iter=120, max_leaf_nodes=7,
            min_samples_leaf=35, l2_regularization=8, learning_rate=.05,
            early_stopping=False, random_state=42)
        model.fit(matrix(part), y, sample_weight=np.array([1/counts[r["market"]] for r in part]))
        return model
    with threadpool_limits(limits=2):
        direct = fit(train, "success")
        quote = fit(train, "quote_reversal")
        fill = fit(train, "filled")
        conditional = fit([r for r in train if r["filled"]], "success")
        if any(m is None for m in (direct, quote, fill, conditional)):
            return {"status": "insufficient_class_variation"}
        def scores(part):
            x = matrix(part)
            p = lambda model: model.predict_proba(x)[:, 1]
            return {"direct": p(direct).tolist(), "quote": p(quote).tolist(),
                    "conditional": (p(fill)*p(conditional)).tolist()}
        vp, tp = scores(valid), scores(test)
    results = {}
    for name in vp:
        threshold = threshold_for_coverage(valid, vp[name])
        validation = describe(valid, vp[name], threshold)
        testing = describe(test, tp[name], threshold)
        results[name] = {"threshold": threshold, "validation": validation, "test": testing,
                         "test_precision_delta_95": compare_scores(test, tp[name], threshold)
                             ["precision_delta_bootstrap_95"]}
    chosen = max(results, key=lambda k: (results[k]["validation"]["precision"] or 0,
                                         results[k]["validation"]["coverage"]))
    return {"status": "exploratory", "validation_selected": chosen,
            "baseline_validation": baseline(valid), "baseline_test": baseline(test),
            "models": results, "warning": "Matched validation coverage is approximately 60%. "
            "Quote touches ignore fills. The archive has been reused and needs fresh forward validation."}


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

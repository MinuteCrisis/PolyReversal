"""Freeze an experimental policy and evaluate only subsequently recorded markets."""
import argparse
import json
import time
from pathlib import Path

from .sequential_live_eval import grouped_brier
from .sequential_research import Config, FAMILIES, fit_grouped, load_candidates, outcomes, probability, select
from .sequential_transfer import baseline, compare, read_rows


def freeze(rows, now):
    settled = [r for r in rows if r["available"] <= now and r["start"]+900 <= now]
    periods = sorted({r["start"] for r in settled})
    if len(periods) < 10:
        raise ValueError("At least ten settled intervals are required")
    cutoff = periods[int(.7*len(periods))]
    train = [r for r in settled if r["start"] < cutoff and r["available"] <= cutoff]
    valid = [r for r in settled if r["start"] >= cutoff]
    if len({r["success"] for r in train}) < 2 or not valid:
        raise ValueError("Insufficient settled training or validation labels")
    models = []
    for family, keys in FAMILIES.items():
        for penalty in (.2, 1.0):
            model = fit_grouped(train, penalty, keys=keys)
            probs = [probability(model, r["features"]) for r in valid]
            models.append((grouped_brier(valid, probs), family, penalty, model, probs))
    brier, family, penalty, model, probs = min(models, key=lambda x: x[0])
    base = baseline(valid)
    choices = []
    for threshold in (.2, .3, .4, .5, .6, .7, .8):
        result = outcomes(valid, select(valid, probs, threshold))
        if (result["selected"] >= 5 and result["coverage"] >= .5
                and result["precision"] > base["precision"]
                and result["net_pnl_per_eligible_market"] >= base["net_pnl_per_eligible_market"]):
            choices.append((result["precision"], result["coverage"], threshold))
    if choices:
        threshold = max(choices)[2]
    else:
        # Shadow-only threshold chosen from scores for roughly 70% market coverage.
        maxima = {}
        for r,p in zip(valid, probs):
            maxima[r["market"]] = max(maxima.get(r["market"], 0), p)
        ordered = sorted(maxima.values(), reverse=True)
        threshold = ordered[max(0, int(.7*len(ordered))-1)]
    return {"model": model, "threshold": threshold, "family": family, "penalty": penalty,
            "frozen_at": now, "forward_start": (int(now)//900+1)*900,
            "validation_brier": brier, "validation_baseline": base,
            "validation_policy": outcomes(valid, select(valid, probs, threshold)),
            "passed_validation_gate": bool(choices), "mode": "research_shadow_only",
            "settings": {"max_gap": 15, "max_age": 15, "stride": 30, "cross_asset": True}}


def forward(artifact, db):
    settings = artifact["settings"]
    rows = load_candidates(db, Config(max_age=settings["max_age"]), settings["max_gap"],
                           settings["stride"], settings["cross_asset"], artifact["forward_start"])
    if not rows:
        return {"status": "waiting_for_settled_forward_markets", "forward_start": artifact["forward_start"]}
    return {"status": "evaluated", "forward_start": artifact["forward_start"],
            "comparison": compare(rows, artifact),
            "warning": "Shadow simulation with sampled books. No real orders."}


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--cache", required=True)
    f.add_argument("--artifact", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("--artifact", required=True)
    e.add_argument("--db", required=True)
    e.add_argument("--output", required=True)
    args = p.parse_args()
    path = Path(args.artifact)
    if args.command == "freeze":
        artifact = freeze(read_rows(args.cache), time.time())
        with path.open("x", encoding="utf-8") as f:
            json.dump(artifact, f, indent=2, allow_nan=False)
        print(json.dumps({k:v for k,v in artifact.items() if k != "model"}, indent=2))
    else:
        artifact = json.loads(path.read_text(encoding="utf-8"))
        report = forward(artifact, args.db)
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

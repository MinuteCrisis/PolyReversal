"""Compare an experimental predictor with the baseline on its held-out period."""
import argparse
import json
import sqlite3
import time
from pathlib import Path

from .models import Snapshot
from .simulator import Config, Simulator
from .predictor import opportunities, policy_probability, signal_economics, metrics


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--model", required=True)
    p.add_argument("--forward", action="store_true", help="Evaluate intervals after the model was frozen")
    args = p.parse_args()
    artifact = json.loads(Path(args.model).read_text(encoding="utf-8"))
    config = Config(**artifact["config"])
    start = artifact["forward_start"] if args.forward else artifact["test_start"]
    cutoff = time.time()
    if start >= cutoff:
        print(json.dumps({"status": "waiting_for_forward_intervals", "start": start, "cutoff": cutoff}))
        return
    with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts>=? AND ts<=? ORDER BY ts,market",
            (start, cutoff))]
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))
    results = {}
    for name, predictor in (("baseline", None), ("experimental", artifact)):
        result = Simulator(config, predictor).run(rows, outcomes, as_of=cutoff, resolution_times=times)
        results[name] = {k: result[k] for k in ("ending", "cash", "trades", "hedge_completion_rate",
                                               "max_drawdown_settled")}
        results[name]["open_positions"] = len(result["open_positions"])
    records = opportunities(rows, outcomes, times, config)
    probabilities = [policy_probability(artifact, r["features"]) for r in records]
    print(json.dumps({"start": start, "cutoff": cutoff, "forward": args.forward,
                      "portfolio": results, "signals": {
                          "baseline": signal_economics(records, [1]*len(records), 0),
                          "experimental": signal_economics(records, probabilities, artifact["threshold"]),
                          "prediction_metrics": metrics(records, probabilities, artifact["threshold"])},
                      "warning": "Simulated fills and cost-basis open positions."}, indent=2))


if __name__ == "__main__":
    main()

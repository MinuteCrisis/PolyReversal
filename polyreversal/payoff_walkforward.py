"""Evaluate payoff gates on successive, purged chronological portfolio blocks."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from . import payoff_gate_study as payoff
from .delayed_merge_research import DelayedMergeSimulator
from .entry_portfolio_study import portfolio_rows
from .prearmed_entry_calibration import load_records
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .simulator import Config


def splits(records, training=12, validation=4, testing=4):
    if min(training, validation, testing) < 1:
        raise ValueError("Positive interval counts required")
    periods = sorted({r["start"] for r in records})
    for i in range(training+validation, len(periods)-testing+1, testing):
        a, b = periods[i-validation], periods[i]
        stop = periods[i+testing] if i+testing < len(periods) else float("inf")
        train = [r for r in records if r["start"] < a and r["available"] <= a]
        valid = [r for r in records if a <= r["start"] < b and r["available"] <= b]
        test = [r for r in records if b <= r["start"] < stop]
        yield a, b, train, valid, test


def run(path, hours=24, as_of=None, training=12, validation=4, testing=4):
    if hours <= 0:
        raise ValueError("Positive hours required")
    now = time.time() if as_of is None else as_of
    folds = []
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        records = load_records(db, now, hours)
        for a, b, train, valid, test in splits(records, training, validation, testing):
            if min(len(train), len(valid), len(test)) < 5:
                continue
            model = payoff.fit(train)
            threshold = payoff.choose_threshold(model, valid)
            snapshots, outcomes, times = portfolio_rows(db, test, now)
            end = max(r["available"] for r in test)+1
            policy = {"model": model, "threshold": threshold}
            scenarios = {}
            for name, config in (("base", Config()), ("conservative", replace(Config(), latency=3,
                    execution_depth=.5, execution_slippage=.01))):
                baseline = PrearmedHedgeSimulator(config).run(snapshots, outcomes, as_of=end, resolution_times=times)
                gate = DelayedMergeSimulator(config, payoff_policy=policy).run(snapshots, outcomes,
                    as_of=end, resolution_times=times)
                scenarios[name] = {"baseline_pnl": baseline["net_profit"], "gate_pnl": gate["net_profit"],
                    "delta": gate["net_profit"]-baseline["net_profit"], "baseline_trades": baseline["trades"],
                    "gate_trades": gate["trades"]}
            folds.append({"validation_start": a, "test_start": b, "train": len(train),
                          "validation": len(valid), "test": len(test), "threshold": threshold,
                          "scenarios": scenarios})
    totals = {name: {k: sum(f["scenarios"][name][k] for f in folds)
                     for k in ("baseline_pnl", "gate_pnl", "delta", "baseline_trades", "gate_trades")}
              for name in ("base", "conservative")}
    return {"status": "evaluated" if folds else "insufficient", "as_of": now, "hours": hours,
            "intervals_per_split": {"training": training, "validation": validation, "testing": testing},
            "folds": folds, "totals": totals, "warning": "Each fold starts with $25. "
            "Complete eligible markets only, assumed fills, exploratory reused history. "
            "Totals sum independent fold P&Ls and do not compound capital."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--as-of", type=float)
    p.add_argument("--training", type=int, default=12)
    p.add_argument("--validation", type=int, default=4)
    p.add_argument("--testing", type=int, default=4)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.hours, a.as_of, a.training, a.validation, a.testing)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()

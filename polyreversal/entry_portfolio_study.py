"""Validate the calibrated entry gate with shared paper capital."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from .delayed_merge_research import DelayedMergeSimulator
from .models import Snapshot
from .prearmed_entry_calibration import KEYS, evaluate, load_records, predict, score
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .sequential_research import fit_grouped
from .simulator import Config


def portfolio_rows(db, test, now):
    outcomes, times, snapshots = {}, {}, []
    for r in test:
        market = r["market"]
        outcome, resolved = db.execute("SELECT outcome,resolved_at FROM markets WHERE id=?", (market,)).fetchone()
        outcomes[market], times[market] = outcome, resolved
        snapshots.extend(Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE market=? AND ts<=? ORDER BY ts", (market, now)))
    snapshots.sort(key=lambda s: (s.ts, s.market))
    return snapshots, outcomes, times


def run(path, hours=24, kind="logistic", as_of=None):
    if hours <= 0:
        raise ValueError("Positive hours required")
    now = time.time() if as_of is None else as_of
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        records = load_records(db, now, hours)
        from . import payoff_gate_study as payoff
        report = payoff.evaluate(records) if kind == "payoff" else evaluate(records)
        if report["status"] != "evaluated":
            return report
        a, b = report["validation_start"], report["test_start"]
        train = [r for r in records if r["start"] < a and r["available"] <= a]
        valid = [r for r in records if a <= r["start"] < b and r["available"] <= b]
        if kind == "payoff":
            model = payoff.fit(train)
            threshold = payoff.choose_threshold(model, valid)
        else:
            model = fit_grouped(train, keys=KEYS)
            vp = [predict(model, r) for r in valid]
            threshold = max((0, .4, .55, .7, .85, 1.01), key=lambda t: score(valid, vp, t)["net_pnl"])
        test = [r for r in records if r["start"] >= b]
        snapshots, outcomes, times = portfolio_rows(db, test, now)
    end = max((r["available"] for r in test), default=now)+1
    policy = {"model": model, "threshold": threshold}
    results = {}
    for name, config in (("base", Config()), ("conservative", replace(Config(), latency=3,
            execution_depth=.5, execution_slippage=.01))):
        baseline = PrearmedHedgeSimulator(config).run(snapshots, outcomes, as_of=end, resolution_times=times)
        simulator = (DelayedMergeSimulator(config, payoff_policy=policy) if kind == "payoff" else
                     DelayedMergeSimulator(config, entry_policy=policy))
        gated = simulator.run(snapshots, outcomes,
            as_of=end, resolution_times=times)
        fields = ("starting", "ending", "net_profit", "trades", "max_drawdown_settled")
        results[name] = {"baseline": {k: baseline[k] for k in fields},
                         "gate": {k: gated[k] for k in fields},
                         "delta_pnl": gated["net_profit"]-baseline["net_profit"]}
    return {"status": "evaluated", "as_of": now, "test_start": b, "test_markets": len(test),
            "kind": kind, "threshold": threshold, "scenarios": results,
            "warning": "Exploratory portfolio replay restricted to complete, eligible test markets. "
                       "The model and threshold were selected before the test boundary. "
                       "Assumed fills and omitted incomplete markets can bias results."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--kind", choices=("logistic", "payoff"), default="logistic")
    p.add_argument("--as-of", type=float)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.hours, a.kind, a.as_of)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

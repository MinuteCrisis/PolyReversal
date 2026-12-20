"""Compare bounded adaptive sizing on chronological portfolios."""
import argparse
import json
import sqlite3
from dataclasses import replace
from pathlib import Path

from .models import Snapshot
from .pnl_optimizer import compact
from .simulator import Config, Simulator


def evaluate(rows, outcomes, times, config=Config()):
    starts = sorted({s.start for s in rows if s.market in outcomes})
    if len(starts) < 20:
        return {"status": "insufficient_intervals"}
    a, b = starts[int(.6*len(starts))], starts[int(.8*len(starts))]
    def block(lo, hi, purge):
        return [s for s in rows if s.market in outcomes and lo <= s.start < hi
                and (not purge or times.get(s.market, s.end+86400) <= hi)]
    train, valid, test = block(float("-inf"), a, True), block(a, b, True), block(b, float("inf"), False)
    if not all((train, valid, test)):
        return {"status": "insufficient_settled_blocks"}
    def run(data, c):
        result = Simulator(c).run(data, outcomes, resolution_times=times)
        days = max(1, (max(s.end for s in data)-min(s.start for s in data))/86400)
        return compact(result, days)
    def utility(result):
        return result["net_profit"]-result["max_drawdown_settled"]
    base_train, base_valid = run(train, config), run(valid, config)
    options = []
    for strength in (10, 30, 60):
        c = replace(config, allocation_mode="adaptive", allocation_strength=strength)
        training = run(train, c)
        if training["trades"] >= 10:
            options.append((utility(training), c, training))
    finalists = []
    for _, c, training in sorted(options, key=lambda x: x[0], reverse=True):
        validation = run(valid, c)
        finalists.append((utility(validation), c, training, validation))
    eligible = [x for x in finalists if x[3]["trades"] >= 10 and x[3]["net_profit"] > 0
                and x[0] > utility(base_valid)]
    chosen = max(eligible, key=lambda x: x[0]) if eligible else None
    report = {"status": "evaluated", "cutoffs": [a, b], "selected": bool(chosen),
              "training_baseline": base_train, "validation_baseline": base_valid,
              "test_baseline": run(test, config),
              "warning": "Each block starts at $25 with cold-start allocation. Simulated fills only."}
    if chosen:
        _, c, training, validation = chosen
        report.update(strength=c.allocation_strength, training=training, validation=validation,
                      test=run(test, c))
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots ORDER BY ts,market")]
    report = evaluate(rows, outcomes, times)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

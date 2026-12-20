"""Compare predeclared hedge ceilings on matched chronological portfolios."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from .fixed_portfolio_eval import evaluate
from .indexed_portfolio_eval import index_snapshots
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .prearmed_hedge_simulator import scheduled_target as scheduled


def target_rule(label):
    return scheduled if label == "scheduled" else lambda original, elapsed: original


def run(path):
    results = {}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        index_snapshots(db)
        now = time.time()
        for label, initial in (("scheduled", .80), ("fixed90", .90),
                               ("fixed95", .95), ("fixed97", .97)):
            options = {"study": {"controller": "drawdown", "pair_target": initial}}
            with patch("polyreversal.prearmed_hedge_simulator.scheduled_target", target_rule(label)):
                results[label] = evaluate(db, now, ["study"], ["base", "conservative"],
                    simulator_factory=PrearmedHedgeSimulator, preset_options=options)
    return {"policies": results, "warning": "Exploratory reused data. Fixed targets and schedule "
            "use only elapsed time and configured limits. Each block starts with $25."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"output": a.output}))


if __name__ == "__main__":
    main()

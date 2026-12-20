"""Evaluate a predeclared time-dependent hedge target on portfolio archives."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .adaptive_hedge_simulator import AdaptiveHedgeSimulator
from .fixed_portfolio_eval import evaluate


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        now = time.time()
        fixed = evaluate(db, now, ["baseline", "static_target97"], ["base", "conservative"],
                         fee_scenario="current_category")
        adaptive = evaluate(db, now, ["baseline"], ["base", "conservative"],
                            fee_scenario="current_category", simulator_factory=AdaptiveHedgeSimulator)
    report = {"fixed": fixed, "adaptive": adaptive,
              "schedule": {"initial": .8, "60s": .9, "120s": .95, "180s": .97},
              "warning": "Exploratory portfolio replay. Schedule fixed in advance. "
                         "Simulated execution and incomplete archives limit inference."}
    Path(a.output).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"fixed": fixed["status"], "adaptive": adaptive["status"], "output": a.output}))


if __name__ == "__main__":
    main()

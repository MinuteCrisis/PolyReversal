"""Compare the experimental daily exposure guard against the frozen simulator."""
import argparse
import json
import sqlite3
import time
from pathlib import Path

from .fixed_portfolio_eval import evaluate
from .risk_budget_simulator import BudgetSimulator


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        now = time.time()
        baseline = evaluate(db, now, ["baseline"], ["base", "conservative"],
                            fee_scenario="current_category")
        guarded = evaluate(db, now, ["baseline"], ["base", "conservative"],
                           fee_scenario="current_category", simulator_factory=BudgetSimulator)
    result = {"baseline": baseline, "guarded": guarded,
              "warning": "Experimental worst-case exposure guard. Historical simulated fills "
                         "and independent block balances do not establish future profitability."}
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"baseline_status": baseline["status"], "guarded_status": guarded["status"],
                      "output": a.output}))


if __name__ == "__main__":
    main()

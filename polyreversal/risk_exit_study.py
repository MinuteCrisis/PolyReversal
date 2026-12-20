"""Compare causal risk exits on matched prearmed-budget portfolios."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .fixed_portfolio_eval import evaluate
from .indexed_portfolio_eval import index_snapshots
from .prearmed_budget_simulator import PrearmedBudgetSimulator

PRESETS = {
    "hold": {"controller": "drawdown"},
    "sell_stop05": {"controller": "drawdown", "exit_policy": "sell", "stop_bid": .05, "max_wait": 180},
    "sell_stop10": {"controller": "drawdown", "exit_policy": "sell", "stop_bid": .10, "max_wait": 180},
    "sell_wait60": {"controller": "drawdown", "exit_policy": "sell", "stop_bid": .05, "max_wait": 60},
    "hedge_stop05": {"controller": "drawdown", "exit_policy": "hedge", "stop_bid": .05, "max_wait": 180},
}


def run(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        index_snapshots(db)
        result = evaluate(db, time.time(), list(PRESETS), ["base", "conservative"],
            simulator_factory=PrearmedBudgetSimulator, preset_options=PRESETS,
            fee_scenario="current_category")
    result["warning"] = ("Exploratory reused history. Each policy starts with $25 per block. "
                         "Risk exits depend on observed liquidity and simulated latency. "
                         "No policy is promoted.")
    return result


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

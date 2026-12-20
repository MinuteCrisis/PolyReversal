"""Compare prearmed and budget policies on identical historical portfolio blocks."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .fixed_portfolio_eval import evaluate
from .indexed_portfolio_eval import index_snapshots
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .risk_budget_simulator import BudgetSimulator


def evaluate_policy(path, name, now):
    from .prearmed_budget_simulator import PrearmedBudgetSimulator
    factory = {"budget": BudgetSimulator, "prearmed": PrearmedHedgeSimulator,
               "combined": PrearmedBudgetSimulator}[name]
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        index_snapshots(db)
        return evaluate(db, now, ["drawdown_control"], ["base", "conservative"],
                        fee_scenario="current_category", simulator_factory=factory)


def run(path, workers=2):
    if not 1 <= workers <= 3:
        raise ValueError("Workers must be between 1 and 3")
    now = time.time()
    names = ("budget", "prearmed", "combined")
    if workers == 1:
        results = {name: evaluate_policy(str(path), name, now) for name in names}
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {name: pool.submit(evaluate_policy, str(path), name, now) for name in names}
            results = {name: future.result() for name, future in futures.items()}
    return {"policies": results, "warning": "Exploratory historical blocks with assumed fees and fills. "
            "Each block starts at $25. No policy is promoted by this comparison."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--workers", type=int, choices=(1, 2, 3), default=2)
    a = p.parse_args()
    result = run(a.db, a.workers)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"output": a.output}))


if __name__ == "__main__":
    main()

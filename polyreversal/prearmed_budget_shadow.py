"""Persistent isolated paper comparison for prearmed hedges with a daily budget."""
import argparse
import json
import logging
import time
from pathlib import Path

from .daily_budget_shadow import update
from .prearmed_budget_simulator import PrearmedBudgetSimulator
from .supervisor import exclusive


def publish(source, state, output):
    result = update(source, state, candidate_factory=PrearmedBudgetSimulator,
                    candidate_file="prearmed_budget_simulator.py", candidate_name="prearmed_budget")
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix+".tmp")
    temporary.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-budget-shadow.sqlite")
    p.add_argument("--output", default="reports/prearmed-budget-shadow.json")
    p.add_argument("--interval", type=float)
    a = p.parse_args()
    if a.interval is not None and a.interval < 1:
        p.error("Interval must be at least one second")
    if a.interval is None:
        print(json.dumps(publish(a.db, a.state, a.output), indent=2))
        return
    with exclusive(Path(a.state).with_suffix(".lock")):
        while True:
            try:
                publish(a.db, a.state, a.output)
            except Exception:
                logging.exception("Prearmed budget shadow update failed")
            time.sleep(a.interval)


if __name__ == "__main__":
    main()

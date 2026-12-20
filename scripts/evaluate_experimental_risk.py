"""Compare the experimental risk guard with prearmed on a research archive."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from polyreversal.experimental_prearmed_risk import ExperimentalPrearmedRisk
from polyreversal.fixed_portfolio_eval import evaluate
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/historical-polyorderbooks-15m.sqlite")
    p.add_argument("--as-of", type=float, default=None)
    p.add_argument("--output", default="reports/experimental-risk-historical.json")
    a = p.parse_args()
    cutoff = time.time() if a.as_of is None else a.as_of
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        results = {name: evaluate(db, cutoff, presets=["baseline"],
                    stresses=["base", "conservative", "severe"], simulator_factory=factory)
                   for name, factory in (("prearmed", PrearmedHedgeSimulator),
                                         ("experimental_risk", ExperimentalPrearmedRisk))}
    Path(a.output).write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
    print(a.output)


if __name__ == "__main__":
    main()

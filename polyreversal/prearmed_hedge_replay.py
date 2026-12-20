"""Compare pre-positioned hedge limits with delayed crossing orders."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .adaptive_hedge_simulator import AdaptiveHedgeSimulator
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .fixed_portfolio_eval import evaluate


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        now = time.time()
        results = {}
        for name, factory in (("delayed", AdaptiveHedgeSimulator), ("prearmed", PrearmedHedgeSimulator)):
            results[name] = evaluate(db, now, ["baseline"], ["base", "conservative"],
                                     fee_scenario="current_category", simulator_factory=factory)
    results["warning"] = ("Prearmed fills assume a resting limit was accepted after latency. "
                          "Only displayed marketable depth is counted, with taker fees. "
                          "Queue priority and actual fills remain unverified.")
    Path(a.output).write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"output": a.output}))


if __name__ == "__main__":
    main()

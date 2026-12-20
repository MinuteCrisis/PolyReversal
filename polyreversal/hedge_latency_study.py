"""Compare standing hedge assumptions with reactive order latency."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .fixed_portfolio_eval import evaluate
from .indexed_portfolio_eval import index_snapshots
from .prearmed_hedge_simulator import PrearmedHedgeSimulator


class ReactiveHedgeSimulator(PrearmedHedgeSimulator):
    """Submit the hedge after a qualifying quote, then wait for execution."""

    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self.prearm = False


def run(path):
    results = {}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        index_snapshots(db)
        now = time.time()
        for name, factory in (("standing", PrearmedHedgeSimulator),
                              ("reactive", ReactiveHedgeSimulator)):
            results[name] = evaluate(db, now, ["study"], ["base", "conservative", "severe"],
                simulator_factory=factory, preset_options={"study": {"controller": "drawdown"}},
                fee_scenario="current_category")
    return {"policies": results, "warning": "Reactive orders incur the configured execution "
            "delay after a qualifying quote. Standing orders assume displayed depth is "
            "available immediately after initial placement latency. Neither model verifies "
            "queue priority or actual execution. Each chronological block starts at $25."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = run(args.db)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"output": args.output}))


if __name__ == "__main__":
    main()

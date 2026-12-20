"""Compare fixed first-leg price ceilings in chronological portfolio blocks."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import fixed_portfolio_eval as portfolios
from .prearmed_hedge_simulator import PrearmedHedgeSimulator


def run(path, fee_scenario="recorded", indexed=False):
    presets = {"entry_"+str(cents): {"entry": cents/100, "controller": "drawdown"}
               for cents in (12, 15, 18, 20)}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if indexed:
            from .indexed_portfolio_eval import index_snapshots
            index_snapshots(db)
        result = portfolios.evaluate(db, time.time(), list(presets), ["base", "conservative"],
                                     fee_scenario=fee_scenario, preset_options=presets,
                                     simulator_factory=PrearmedHedgeSimulator)
    result["warning"] = ("Exploratory fixed price ceilings on reused historical blocks. "
                         "No rule is promoted. Each block starts with $25. Recorded fees "
                         "may themselves be import assumptions. Blocks are not independent "
                         "forward validation.")
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--fee-scenario", choices=("recorded", "current_category", "zero"),
                   default="recorded")
    p.add_argument("--indexed", action="store_true", help="Use a temporary disk-backed time index")
    a = p.parse_args()
    result = run(a.db, a.fee_scenario, a.indexed)
    path = Path(a.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"status": result["status"], "output": a.output}))


if __name__ == "__main__":
    main()

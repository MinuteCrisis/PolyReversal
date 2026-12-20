"""Run portfolio research with a temporary time index for unindexed archives."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .fixed_portfolio_eval import evaluate, PRESETS, STRESSES


def index_snapshots(db):
    # The source database remains read-only. SQLite spills temporary storage to disk.
    db.execute("PRAGMA temp_store=FILE")
    db.execute("CREATE TEMP TABLE snapshots AS SELECT market,ts,payload FROM main.snapshots")
    db.execute("CREATE INDEX temp.research_snapshot_time ON snapshots(ts,market)")


def run(path, presets=None, stresses=None, fee_scenario="recorded"):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        index_snapshots(db)
        return evaluate(db, time.time(), presets, stresses, fee_scenario=fee_scenario)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--presets", nargs="+", choices=list(PRESETS))
    p.add_argument("--stresses", nargs="+", choices=list(STRESSES))
    p.add_argument("--fee-scenario", choices=("recorded", "current_category", "zero"), default="recorded")
    a = p.parse_args()
    result = run(a.db, a.presets, a.stresses, a.fee_scenario)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"status": result["status"], "output": a.output}))


if __name__ == "__main__":
    main()

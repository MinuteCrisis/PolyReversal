"""Stress execution prices and depth while preserving original signal books."""
import argparse
import json
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

from .models import Snapshot
from .simulator import Config, Simulator


def scenarios(rows, outcomes, times, as_of, config=Config()):
    results = {}
    for name, delay, depth, shift in (
        ("base", config.latency, 1, 0), ("delay", 3, 1, 0),
        ("adverse", 3, .5, .01), ("severe", 5, .25, .02)):
        settings = replace(config, latency=delay, execution_depth=depth, execution_slippage=shift)
        r = Simulator(settings).run(rows, outcomes, as_of=as_of, resolution_times=times)
        results[name] = {"latency": delay, "depth_fraction": depth, "price_penalty": shift,
            **{k:r[k] for k in ("ending", "net_profit", "trades", "max_drawdown_settled")},
            "open_positions": len(r["open_positions"])}
    return results


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--hours", type=float, default=2)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    if a.hours <= 0:
        p.error("--hours must be positive")
    now = time.time()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (now,)))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (now,)))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts>=? AND ts<=? ORDER BY ts,market", (now-a.hours*3600, now))]
    result = {"as_of": now, "snapshots": len(rows), "scenarios": scenarios(rows, outcomes, times, now),
              "warning": "Price penalties apply at execution within the submitted limit. "
                         "These synthetic assumptions do not estimate actual slippage."}
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

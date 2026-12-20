"""Predeclared fee-inclusive pair target comparison on identical recorded books."""
import argparse
import json
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

from .models import Snapshot
from .simulator import Config, Simulator
from .stress import thin_book

TARGETS = (.80, .95, .97, .99)
SCENARIOS = {"base": (1, 1), "delay_3s": (3, 1), "delay_3s_half_depth": (3, .5)}


def evaluate(rows, outcomes, times):
    result = {}
    for name, (delay, depth) in SCENARIOS.items():
        books = rows if depth == 1 else [replace(s, up=thin_book(s.up, depth),
                                                    down=thin_book(s.down, depth)) for s in rows]
        result[name] = {}
        for target in TARGETS:
            config = replace(Config(), pair_target=target, latency=delay)
            r = Simulator(config).run(books, outcomes, resolution_times=times)
            result[name][str(target)] = {k: r[k] for k in (
                "net_profit", "trades", "hedge_completion_rate", "max_drawdown_settled",
                "average_success", "average_failed", "profit_factor")}
    return {"snapshots": len(rows), "markets": len({s.market for s in rows}),
            "scenarios": result, "warning": "Predeclared exploratory comparison. Same resolved "
            "book paths for all targets; market participation can differ due to capital limits. "
            "Simulated fills and immediate pair redemption. No strategy selected."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--hours", type=float, default=6)
    p.add_argument("--last-fraction", type=float, default=1,
                   help="Evaluate only the last fraction of observed 15-minute intervals")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    if a.hours <= 0:
        p.error("--hours must be positive")
    if not 0 < a.last_fraction <= 1:
        p.error("--last-fraction must be in (0, 1]")
    end = time.time()
    start = end-a.hours*3600
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE outcome IS NOT NULL "
                                "AND resolved_at<=?", (end,)))
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL "
                                   "AND resolved_at<=?", (end,)))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts>=? AND ts<=? ORDER BY ts,market", (start, end))]
    rows = [s for s in rows if s.market in outcomes]
    starts = sorted({s.start for s in rows})
    if starts and a.last_fraction < 1:
        cutoff = starts[max(0, int(len(starts)*(1-a.last_fraction)))]
        rows = [s for s in rows if s.start >= cutoff]
    report = evaluate(rows, outcomes, times)
    report.update(start=start, cutoff=end)
    Path(a.output).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

"""Audit blocked candidates and compare portfolio capacity settings."""
import argparse
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from .delayed_merge_research import DelayedMergeSimulator
from .models import Snapshot
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .simulator import Config


def summarize(result):
    events = result["execution_audit"]
    requested = {e["market"] for e in events if e["event"] == "entry_requested"}
    blocked = [(e["market"], e["reason"]) for e in events if e["event"] == "candidate_blocked"]
    return {**{k: result[k] for k in ("starting", "ending", "net_profit", "trades", "max_drawdown_settled",
                                       "hedge_completion_rate")},
            "hedge_exposure_rejections": sum(e["event"] == "exposure_limit_rejected" for e in events),
            "blocked_markets_by_reason": dict(Counter(reason for _, reason in blocked)),
            "blocked_then_requested": len({m for m, _ in blocked} & requested),
            "blocked_never_requested": len({m for m, _ in blocked} - requested)}


def run(path, hours=6, as_of=None):
    if hours <= 0:
        raise ValueError("Positive hours required")
    now = time.time() if as_of is None else as_of
    rows, outcomes, times = [], {}, {}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        cursor = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE s.ts>=? AND s.ts<=? AND m.resolved_at<=?
            AND json_extract(m.payload,'$.start')>=? ORDER BY s.market,s.ts""",
            (now-hours*3600, now, now, now-hours*3600))
        for market, group in groupby(cursor, key=lambda r: r[0]):
            group = list(group)
            history = [Snapshot.parse(json.loads(r[1])) for r in group]
            if not history or group[0][2] not in ("UP", "DOWN"):
                continue
            if max([history[0].ts-history[0].start, history[-1].end-history[-1].ts] +
                   [b.ts-a.ts for a, b in zip(history, history[1:])]) > 15:
                continue
            rows.extend(history)
            outcomes[market], times[market] = group[0][2], group[0][3]
    if not rows:
        return {"status": "insufficient"}
    rows.sort(key=lambda s: (s.ts, s.market))
    end = max(max(s.end+Config().settlement_delay for s in rows), max(times.values()))+1
    base = replace(Config(), controller="drawdown")
    configs = {"baseline": base, "three_positions": replace(base, max_positions=3),
               "smaller_four": replace(base, max_positions=4, initial_fraction=.04,
                                       exposure_fraction=.10),
               "feasible_three": replace(base, max_positions=3, initial_fraction=.06,
                                         exposure_fraction=.20),
               "exposure_22pct": replace(base, exposure_fraction=.22),
               "exposure_24pct": replace(base, exposure_fraction=.24)}
    results = {}
    matches = False
    for name, config in configs.items():
        replay = DelayedMergeSimulator(config).run(rows, outcomes, as_of=end, resolution_times=times, audit=True)
        results[name] = summarize(replay)
        if name == "baseline":
            frozen = PrearmedHedgeSimulator(config).run(rows, outcomes, as_of=end, resolution_times=times)
            matches = replay["trade_details"] == frozen["trade_details"] and replay["ending"] == frozen["ending"]
    sized = DelayedMergeSimulator(base, size_to_initial_target=True).run(rows, outcomes, as_of=end,
                resolution_times=times, audit=True)
    results["initial_target_sizing"] = summarize(sized)
    return {"status": "evaluated", "as_of": now, "hours": hours, "complete_markets": len(outcomes),
            "matches_frozen_baseline": matches,
            "policies": results, "warning": "Exploratory complete-path replay. Block counts are unique "
            "markets per reason and can overlap. Increased capacity can increase total risk. "
            "No live fills or future profitability are established."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=6)
    p.add_argument("--as-of", type=float)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.hours, a.as_of)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

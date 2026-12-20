"""Compare portfolio decisions under hypothetical merge confirmation delays."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .delayed_merge_research import DelayedMergeSimulator
from .models import Snapshot
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .simulator import Config


def run(path, hours=2, delays=(0, 30, 120, 900)):
    if hours <= 0 or not delays:
        raise ValueError("Positive window and at least one delay required")
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        now = time.time()
        end = db.execute("SELECT max(resolved_at) FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (now,)).fetchone()[0]
        if end is None:
            return {"status": "insufficient"}
        start = end - hours * 3600
        markets = list(db.execute("""SELECT id,outcome,resolved_at FROM markets
            WHERE outcome IS NOT NULL AND resolved_at<=? AND json_extract(payload,'$.start')>=?""", (end, start)))
        outcomes = {m: o for m, o, _ in markets}
        times = {m: t for m, _, t in markets}
        rows = [Snapshot.parse(json.loads(payload)) for (payload,) in db.execute("""
            SELECT s.payload FROM snapshots s JOIN markets m ON m.id=s.market
            WHERE s.ts>=? AND s.ts<=? AND m.outcome IS NOT NULL AND m.resolved_at<=?
            AND json_extract(m.payload,'$.start')>=? ORDER BY s.ts,s.market""", (start, end, end, start))]
        settings = json.loads(db.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
    if not rows:
        return {"status": "insufficient", "markets": len(markets)}
    args = dict(as_of=end + max(delays) + config.settlement_delay + 1, resolution_times=times)
    baseline = PrearmedHedgeSimulator(config).run(rows, outcomes, **args)
    scenarios = {}
    for delay in delays:
        result = DelayedMergeSimulator(config, merge_delay=delay).run(rows, outcomes, **args)
        scenarios[str(delay)] = {k: result[k] for k in ("starting", "ending", "net_profit", "trades", "max_drawdown_settled", "hedge_completion_rate")}
        scenarios[str(delay)]["open_positions"] = len(result["open_positions"])
        if delay == 0:
            scenarios[str(delay)]["matches_frozen_baseline"] = result["trade_details"] == baseline["trade_details"] and result["ending"] == baseline["ending"]
    return {"status": "evaluated", "start": start, "end": end, "markets": len(markets),
            "snapshots": len(rows), "scenarios": scenarios,
            "baseline_net_profit": baseline["net_profit"],
            "warning": "Exploratory resolved-market replay, fresh $25. Delays are assumed, not observed. "
                       "No merge transaction costs or failures modeled. Selection and sampled books can bias results."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/predictor-live.sqlite")
    parser.add_argument("--hours", type=float, default=2)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = run(args.db, args.hours)
    Path(args.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

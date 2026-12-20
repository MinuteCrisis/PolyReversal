"""Read-only execution sensitivity checks on recorded public books."""
import argparse
import json
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

from .models import Book, Level, Snapshot
from .simulator import Config, Simulator

SCENARIOS = {
    "base": (None, 1.0),
    "delay_3s": (3.0, 1.0),
    "delay_5s": (5.0, 1.0),
    "half_depth": (None, .5),
    "quarter_depth": (None, .25),
    "delay_3s_half_depth": (3.0, .5),
}


def thin_book(book, fraction):
    return Book(tuple(Level(x.price, x.size*fraction) for x in book.asks),
                tuple(Level(x.price, x.size*fraction) for x in book.bids))


def stress(rows, outcomes, times, as_of, config=Config()):
    results = {}
    for name, (delay, depth) in SCENARIOS.items():
        latency = config.latency if delay is None else delay
        books = rows if depth == 1 else [
            replace(s, up=thin_book(s.up, depth), down=thin_book(s.down, depth)) for s in rows]
        result = Simulator(replace(config, latency=latency)).run(
            books, outcomes, as_of=as_of, resolution_times=times)
        results[name] = {
            "latency_seconds": latency, "displayed_depth_fraction": depth,
            **{k: result[k] for k in ("starting", "ending", "cash", "net_profit", "trades",
                                      "hedge_completion_rate", "max_drawdown_settled")},
            "open_positions": len(result["open_positions"]),
        }
    return results


def stress_database(db, start, cutoff, outcomes, times, config=Config()):
    """Replay in hourly chunks to bound book memory during long campaigns."""
    checkpoints, results, count = {}, {}, 0
    cursor = start - .000001
    while cursor < cutoff:
        end = min(cutoff, cursor+3600)
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts > ? AND ts <= ? ORDER BY ts,market",
            (cursor, end))]
        count += len(rows)
        for name, (delay, depth) in SCENARIOS.items():
            latency = config.latency if delay is None else delay
            books = rows if depth == 1 else [
                replace(s, up=thin_book(s.up, depth), down=thin_book(s.down, depth)) for s in rows]
            result = Simulator(replace(config, latency=latency)).run(
                books, outcomes, as_of=end, resolution_times=times,
                checkpoint=checkpoints.get(name), save_checkpoint=True)
            checkpoints[name] = result.pop("checkpoint")
            results[name] = {
                "latency_seconds": latency, "displayed_depth_fraction": depth,
                **{k: result[k] for k in ("starting", "ending", "cash", "net_profit", "trades",
                                          "hedge_completion_rate", "max_drawdown_settled")},
                "open_positions": len(result["open_positions"]),
            }
        cursor = end
    return count, results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/validation-30d.sqlite")
    parser.add_argument("--hours", type=float, help="Replay only the latest hours, starting with a fresh portfolio")
    parser.add_argument("--output", help="Optional JSON report path")
    args = parser.parse_args()
    if args.hours is not None and args.hours <= 0:
        parser.error("--hours must be positive")
    uri = Path(args.db).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        # A single read transaction keeps the outcome and book views consistent.
        db.execute("BEGIN")
        row = db.execute("SELECT value FROM settings WHERE key IN "
                         "('campaign_started','bot_started','predictor_started') "
                         "ORDER BY CASE key WHEN 'campaign_started' THEN 0 WHEN 'bot_started' THEN 1 ELSE 2 END LIMIT 1").fetchone()
        if row is None:
            parser.error("Database has no campaign or bot start time")
        started = json.loads(row[0])
        cutoff = time.time()
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (cutoff,)))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL AND resolved_at<=?", (cutoff,)))
        db.commit()
        start = max(started, cutoff-args.hours*3600) if args.hours else started
        count, results = stress_database(db, start, cutoff, outcomes, times)
    report = json.dumps({"started": start, "cutoff": cutoff, "snapshots": count,
                      "scenarios": results,
                      "warning": "Sampled-book sensitivity only. Actual fills may differ."}, indent=2)
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()

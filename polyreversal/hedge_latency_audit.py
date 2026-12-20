"""Measure quote persistence after simulated prearmed hedge fills."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .models import Snapshot, max_buy_price
from .liquidity import LiquidityLedger
from .prearmed_hedge_simulator import scheduled_target
from .simulator import Config


def inspect(trade, later, config, delay):
    if delay <= 0:
        raise ValueError("Delay must be positive")
    fills = trade.get("fills", [])
    entries = [f for f in fills if f["leg"] == "entry"]
    hedges = [f for f in fills if f["leg"] == "hedge"]
    if not entries or not hedges:
        return []
    opened = next((t["ts"] for t in trade["timeline"]
                   if t["state"] == "WAITING_FOR_REVERSAL"), entries[-1]["ts"])
    unit = trade["first_leg_cost"]/trade["first_leg_shares"]
    results = []
    for fill in hedges:
        due = fill["ts"]+delay
        row = later(due)
        base = {"market": trade["market"], "ts": fill["ts"], "quantity": fill["quantity"]}
        if row is None or row.ts-due > config.max_age:
            results.append({**base, "status": "missing_later_quote"})
            continue
        target = scheduled_target(config.pair_target, max(0, fill["ts"]-opened-config.latency))
        limit = max_buy_price(target-unit, row.fee_rate)-config.execution_slippage
        qty, _, _ = LiquidityLedger().quote(row.market, fill["side"], row.book(fill["side"]),
                                             fill["quantity"], limit,
                                             depth_fraction=config.execution_depth)
        results.append({**base, "status": "retained" if qty >= fill["quantity"]-1e-9 else "missed",
                        "later_ts": row.ts, "available_quantity": qty, "limit": limit})
    return results


def run(source, state, delay=2):
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(Path(state).resolve().as_uri()+"?mode=ro", uri=True)) as shadow:
        src.execute("BEGIN")
        settings = json.loads(src.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
        data = json.loads(shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()[0])
        records = []
        for trade in data["checkpoints"]["prearmed"]["trades"]:
            def later(due):
                row = src.execute("""SELECT payload FROM snapshots WHERE market=? AND ts>=? AND ts<=?
                    ORDER BY ts LIMIT 1""", (trade["market"], due, data["watermark"])).fetchone()
                return Snapshot.parse(json.loads(row[0])) if row else None
            records.extend(inspect(trade, later, config, delay))
    from collections import Counter
    return {"watermark": data["watermark"], "delay_seconds": delay,
            "counts": dict(Counter(r["status"] for r in records)), "fills": records,
            "warning": "Quote persistence is a counterfactual check. Resting orders may fill "
                       "before the delayed quote, and queue priority remains unknown."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--delay", type=float, default=2)
    a = p.parse_args()
    print(json.dumps(run(a.db, a.state, a.delay), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

"""Explain observed second-leg opportunities in recorded paper trades."""
import argparse
import json
import sqlite3
import time
from collections import Counter
from pathlib import Path

from .models import Snapshot, fee, max_buy_price, opposite


def diagnose(trade, history, config, target_at=None):
    timeline = trade.get("timeline", [])
    opened = next((x["ts"] for x in timeline if x["state"] == "WAITING_FOR_REVERSAL"), None)
    if opened is None or trade.get("first_leg_shares", 0) <= 0:
        return {"status": "missing_entry"}
    qty = trade["first_leg_shares"]
    unit_cost = trade["first_leg_cost"]/qty
    side = opposite(trade["side"])
    end = min(opened+config.max_wait, max((s.end for s in history), default=opened))
    trail = sorted((s for s in history if opened <= s.ts < end), key=lambda s: s.ts)
    quotes = attempts = fillable = partial = expired = moved = 0
    best = None
    for i, s in enumerate(trail):
        pair_target = target_at(s.ts-opened) if target_at else config.pair_target
        target = max_buy_price(pair_target-unit_cost, s.fee_rate)
        asks = s.book(side).asks
        if not asks or target <= 0:
            continue
        best = min(best, asks[0].price) if best is not None else asks[0].price
        if asks[0].price > target:
            continue
        quotes += 1
        due = s.ts+config.latency
        later = next((x for x in trail[i:] if x.ts >= due), None)
        if later is None or later.ts-due > config.max_age:
            expired += 1
            continue
        attempts += 1
        book = later.book(side)
        q, value = book.fill(qty, target)
        if q <= 0:
            moved += 1
        elif q+1e-9 < qty:
            partial += 1
        else:
            fillable += 1
    return {"status": "completed_pair" if trade.get("completed_pair") else
            "no_quote_crossing" if not quotes else "quote_without_full_fill" if not fillable
            else "full_fill_observed", "side": side, "first_leg_unit_cost": unit_cost,
            "best_opposite_ask": best, "quote_crossings": quotes, "delayed_observations": attempts,
            "full_fill_candidates": fillable, "partial_fill_candidates": partial,
            "missing_or_stale_after_latency": expired, "price_moved_or_no_depth": moved}


def run(path, limit=50):
    from .simulator import Config
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        values = {k: json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_report','bot_settings')")}
        config = Config(**values["bot_settings"]["variants"]["baseline"])
        trades = values["bot_report"]["models"]["baseline"]["trade_details"][-limit:]
        results = []
        for t in trades:
            history = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (t["market"],))]
            results.append({"market": t["market"], "coin": t["coin"], "pnl": t["pnl"],
                            **diagnose(t, history, config)})
    return {"trades": results, "counts": dict(Counter(r["status"] for r in results)),
            "warning": "Counterfactual fill candidates use displayed depth independently per quote. "
                       "Shared liquidity, cash and exposure limits can prevent execution."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--limit", type=int, default=50)
    a = p.parse_args()
    if a.limit < 1:
        p.error("--limit must be positive")
    print(json.dumps(run(a.db, a.limit), indent=2))


if __name__ == "__main__":
    main()

"""Attribute the prearmed hedge stage using recorded books and actual entry fills."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from .loss_postmortem import HistoryCache
from .models import opposite
from .prearmed_hedge_simulator import scheduled_target
from .target_selection import buy_cost


def inspect(trade, history, config):
    entries = [f for f in trade.get("fills", []) if f.get("leg") == "entry"]
    if not entries:
        return {"status": "missing_entry"}
    qty = sum(f["quantity"] for f in entries)
    if qty <= 0:
        return {"status": "invalid_entry"}
    cost = sum(f["notional"]+f["fee"] for f in entries)
    opened = max(f["ts"] for f in entries)
    hedges = [f["ts"] for f in trade.get("fills", []) if f.get("leg") == "hedge"]
    side = opposite(trade["side"])
    end = min([opened+config.max_wait, *(s.end for s in history), *hedges])
    start = opened+config.latency
    trail = [s for s in history if start <= s.ts <= end and s.ts < s.end]
    best_cost = best_margin = None
    crossings = full = partial = 0
    first_cross = None
    for s in trail:
        target = scheduled_target(config.pair_target, max(0, s.ts-opened-config.latency))
        book = s.book(side)
        if not book.asks or qty < s.minimum(side):
            continue
        hedge = buy_cost(book, qty, 1, s.fee_rate)
        if hedge is not None:
            pair_cost = (cost+hedge)/qty
            best_cost = pair_cost if best_cost is None else min(best_cost, pair_cost)
            margin = target-pair_cost
            best_margin = margin if best_margin is None else max(best_margin, margin)
        top = book.asks[0].price
        from .models import max_buy_price
        limit = max_buy_price(target-cost/qty, s.fee_rate)
        if limit <= 0 or top > limit:
            continue
        crossings += 1
        first_cross = s.ts-opened if first_cross is None else first_cross
        filled, _ = book.fill(qty, limit)
        full += filled >= qty-1e-9
        partial += 0 < filled < qty-1e-9
    gaps = ([trail[0].ts-start, max(0, end-trail[-1].ts)] +
            [b.ts-a.ts for a, b in zip(trail, trail[1:])]) if trail else [max(0, end-start)]
    max_gap = max(gaps)
    status = ("insufficient_books" if not trail else "full_depth_crossing" if full else
              "partial_depth_crossing" if partial else "quote_crossing" if crossings else "no_observed_crossing")
    return {"status": status, "entry_quantity": qty, "entry_cost": cost,
            "observations": len(trail), "largest_gap_seconds": max_gap,
            "best_full_depth_pair_cost_per_share": best_cost,
            "best_target_margin_per_share": best_margin, "quote_crossings": crossings,
            "full_depth_crossings": full, "partial_depth_crossings": partial,
            "first_cross_seconds_after_entry": first_cross}


def run(source, state):
    from .daily_budget_shadow import identity
    from .simulator import Config
    uri = lambda p: Path(p).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri(source), uri=True)) as db, \
            closing(sqlite3.connect(uri(state), uri=True)) as shadow:
        db.execute("BEGIN")
        saved = shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if not saved:
            return {"status": "not_started"}
        data = json.loads(saved[0])
        settings = json.loads(db.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
        if data["signature"] != identity(config, "prearmed_hedge_simulator.py"):
            return {"status": "configuration_changed"}
        cache = HistoryCache()
        records = []
        for trade in data["checkpoints"]["prearmed"]["trades"]:
            evidence = inspect(trade, cache.history(db, trade["market"]), config)
            records.append({"market": trade["market"], "coin": trade["coin"], "pnl": trade["pnl"],
                            "completed_pair": trade["completed_pair"], **evidence})
    return {"status": "evaluated", "watermark": data["watermark"], "trades": records,
            "counts": dict(Counter(r["status"] for r in records)),
            "warning": "Observed displayed depth before first hedge only. Gaps can hide crossings; "
                       "no queue, shared liquidity or real fills verified. Best costs are hindsight diagnostics."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    report = run(a.db, a.state)
    Path(a.output).write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "trades"}, indent=2))


if __name__ == "__main__":
    main()

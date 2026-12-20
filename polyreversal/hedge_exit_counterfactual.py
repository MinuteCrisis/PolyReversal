"""Trade-matched exit sensitivity for the prearmed paper hedge stage."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .daily_budget_shadow import identity
from .loss_postmortem import HistoryCache
from .models import fill_fee
from .simulator import Config

RULES = {"wait_60": (60, None), "wait_120": (120, None), "wait_180": (180, None),
         "bid_05": (None, .05), "bid_10": (None, .10)}


def evaluate_trade(trade, history, rule, config=Config(), depth=1, slippage=0, max_gap=15):
    if not 0 < depth <= 1 or slippage < 0 or max_gap <= 0:
        raise ValueError("Invalid execution assumptions")
    wait, stop = RULES[rule]
    fills = trade.get("fills", [])
    entries = [f for f in fills if f.get("leg") == "entry"]
    if not entries:
        return {"status": "censored", "reason": "missing_entry"}
    qty = sum(f["quantity"] for f in entries)
    cost = sum(f["notional"]+f["fee"] for f in entries)
    opened = max(f["ts"] for f in entries)
    hedged = [f["ts"] for f in fills if f.get("leg") == "hedge"]
    deadline = min(opened+config.max_wait, *(hedged or [float("inf")]),
                   *(s.end for s in history))
    start = opened+config.latency
    trail = sorted((s for s in history if start <= s.ts < deadline), key=lambda s: s.ts)
    last = start
    for i, s in enumerate(trail):
        if s.ts-last > max_gap:
            return {"status": "censored", "reason": "book_gap"}
        last = s.ts
        bids = s.book(trade["side"]).bids
        triggered = ((wait is not None and s.ts-opened >= wait) or
                     (stop is not None and bids and bids[0].price <= stop))
        if not triggered or not bids:
            continue
        execution = next((x for x in history if x.ts >= s.ts+config.latency), None)
        if execution is None or execution.ts-s.ts-config.latency > max_gap or execution.ts >= s.end:
            return {"status": "censored", "reason": "missing_execution"}
        if qty < execution.minimum(trade["side"]):
            return {"status": "unchanged", "pnl": trade["pnl"], "delta": 0.0}
        remaining, levels = qty, []
        for level in execution.book(trade["side"]).bids:
            if level.price < max(slippage, bids[0].price-slippage)-1e-9:
                break
            q = min(remaining, level.size*depth)
            if q:
                levels.append((level.price, q))
                remaining -= q
            if remaining <= 1e-9:
                break
        if remaining > 1e-9:
            return {"status": "unchanged", "pnl": trade["pnl"], "delta": 0.0}
        proceeds = sum(p*q for p, q in levels)-fill_fee(levels, execution.fee_rate)-qty*slippage
        pnl = proceeds-cost
        return {"status": "sold", "pnl": pnl, "delta": pnl-trade["pnl"],
                "trigger_seconds": s.ts-opened}
    if not trail or deadline-last > max_gap:
        return {"status": "censored", "reason": "book_gap"}
    return {"status": "unchanged", "pnl": trade["pnl"], "delta": 0.0}


def run(source, state, depth=1, slippage=0):
    uri = lambda p: Path(p).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri(source), uri=True)) as db, closing(sqlite3.connect(uri(state), uri=True)) as shadow:
        db.execute("BEGIN")
        row = shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if not row:
            return {"status": "not_started"}
        data = json.loads(row[0])
        settings = json.loads(db.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
        if identity(config, "prearmed_hedge_simulator.py") != data["signature"]:
            return {"status": "configuration_changed"}
        cache, records = HistoryCache(), []
        for trade in data["checkpoints"]["prearmed"]["trades"]:
            history = cache.history(db, trade["market"])
            records.append({"market": trade["market"], "coin": trade["coin"], "baseline": trade["pnl"],
                "rules": {name: evaluate_trade(trade, history, name, config, depth, slippage) for name in RULES}})
    common = [r for r in records if all(v["status"] != "censored" for v in r["rules"].values())]
    summary = {name: {"sold": sum(r["rules"][name]["status"] == "sold" for r in common),
                      "pnl": sum(r["rules"][name]["pnl"] for r in common),
                      "delta": sum(r["rules"][name]["delta"] for r in common)} for name in RULES}
    return {"status": "evaluated", "watermark": data["watermark"], "depth": depth, "slippage": slippage,
            "common_trades": len(common), "censored_trades": len(records)-len(common),
            "baseline_pnl": sum(r["baseline"] for r in common), "summary": summary, "trades": records,
            "warning": "Trade-matched hypothetical full sales. Assumes immediate cancellation of pending hedges; "
                       "capital reuse and queue priority excluded. Historical results are exploratory."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--depth", type=float, default=1)
    p.add_argument("--slippage", type=float, default=0)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    if not 0 < a.depth <= 1 or a.slippage < 0:
        p.error("Invalid depth or slippage")
    r = run(a.db, a.state, a.depth, a.slippage)
    Path(a.output).write_text(json.dumps(r, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in r.items() if k != "trades"}, indent=2))


if __name__ == "__main__":
    main()

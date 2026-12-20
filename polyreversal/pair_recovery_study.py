"""Compare recovery policies after independently submitted pair FOKs diverge."""
import argparse
import json
import sqlite3
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .models import Book, Level, Snapshot, fill_fee, max_buy_price, opposite
from .simultaneous_pair_study import replay
from .target_selection import buy_cost


def sell_value(book, quantity, limit, rate):
    remaining, fills = quantity, []
    for level in book.bids:
        if level.price < limit-1e-9:
            break
        take = min(remaining, level.size)
        if take > 0:
            fills.append((level.price, take))
            remaining -= take
        if remaining <= 1e-9:
            break
    if remaining > 1e-9 or not fills:
        return None
    return sum(p*q for p, q in fills)-fill_fee(fills, rate)


def reduced_book(book, fraction):
    return Book(tuple(Level(x.price, x.size*fraction) for x in book.asks),
                tuple(Level(x.price, x.size*fraction) for x in book.bids))


def recover(history, result, outcome, mode, quantity=5, ceiling=.99, latency=1, max_age=15,
            depth_fraction=1, slippage=0):
    """After a single fill, attempt one delayed FOK recovery or hold to settlement."""
    if (mode not in ("hold", "sell", "hedge") or latency <= 0 or max_age <= 0
            or not 0 < depth_fraction <= 1 or slippage < 0):
        raise ValueError("Invalid recovery settings")
    if result["status"] == "censored":
        return {"pnl": None, "action": "censored"}
    execution_index = next((i for i, s in enumerate(history)
                            if s.ts >= result["signal_ts"]+latency), None)
    if execution_index is None:
        return {"pnl": None, "action": "censored"}
    execution = history[execution_index]
    if execution.ts-result["signal_ts"]-latency > max_age:
        return {"pnl": None, "action": "censored"}
    if execution.ts >= execution.end:
        return {"pnl": None, "action": "censored"}
    if result["status"] != "single_leg":
        return {"pnl": result["pnl"], "action": result["status"]}
    index = execution_index
    side = "UP" if result["costs"][0] is not None else "DOWN"
    cost = result["costs"][0 if side == "UP" else 1]
    terminal = quantity if outcome == side else 0
    for i in range(index, len(history)):
        signal = history[i]
        if mode == "hold" or signal.ts >= signal.end:
            break
        recovery_side = side if mode == "sell" else opposite(side)
        if quantity < signal.minimum(recovery_side)-1e-9:
            continue
        if mode == "sell":
            bids = signal.book(side).bids
            if not bids:
                continue
            limit = bids[0].price
        else:
            limit = max_buy_price(ceiling-cost/quantity, signal.fee_rate)
            asks = signal.book(opposite(side)).asks
            if not asks or asks[0].price > limit:
                continue
        execution = next((s for s in history[i+1:] if s.ts >= signal.ts+latency), None)
        if execution is None:
            return {"pnl": None, "action": "censored"}
        if execution.ts >= signal.end or execution.ts-signal.ts-latency > max_age:
            return {"pnl": None, "action": "censored"}
        if quantity < execution.minimum(recovery_side)-1e-9:
            break
        if mode == "sell":
            book = reduced_book(execution.book(side), depth_fraction)
            value = sell_value(book, quantity, limit+slippage, execution.fee_rate)
            if value is not None:
                return {"pnl": value-cost-quantity*slippage, "action": "sold"}
        else:
            book = reduced_book(execution.book(opposite(side)), depth_fraction)
            hedge = buy_cost(book, quantity, limit-slippage, execution.fee_rate)
            if hedge is not None and cost+hedge+quantity*slippage <= quantity*ceiling+1e-9:
                return {"pnl": quantity-cost-hedge-quantity*slippage, "action": "hedged"}
        # A failed FOK leaves the original position exposed.
        break
    return {"pnl": terminal-cost, "action": "settled"}


def run(path, ceiling=.99, latency=1, depth_fraction=1, slippage=0):
    totals = {m: {"pnl": 0.0, "actions": {}} for m in ("hold", "sell", "hedge")}
    signals = singles = common = 0
    common_pnl = {m: 0.0 for m in totals}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT s.market,s.payload,m.outcome FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IN ('UP','DOWN')
            ORDER BY s.market,s.ts""")
        for _, group in groupby(rows, lambda r: r[0]):
            group = list(group)
            history = [Snapshot.parse(json.loads(r[1])) for r in group]
            outcome = group[0][2]
            result = replay(history, outcome, ceiling=ceiling, latency=latency)
            if result is None:
                continue
            signals += 1
            singles += result["status"] == "single_leg"
            results = {mode: recover(history, result, outcome, mode, ceiling=ceiling,
                        latency=latency, depth_fraction=depth_fraction, slippage=slippage) for mode in totals}
            if all(r["pnl"] is not None for r in results.values()):
                common += 1
                for mode, r in results.items():
                    common_pnl[mode] += r["pnl"]
            for mode, total in totals.items():
                r = results[mode]
                total["actions"][r["action"]] = total["actions"].get(r["action"], 0)+1
                if r["pnl"] is not None:
                    total["pnl"] += r["pnl"]
    return {"settings": {"ceiling": ceiling, "latency": latency, "recovery_depth_fraction": depth_fraction,
                         "recovery_slippage_per_share": slippage},
            "signals": signals, "single_leg": singles, "policies": totals,
            "common_evaluable_signals": common, "common_pnl": common_pnl,
            "warning": "Isolated simulated FOKs, one recovery attempt, fees included. Censored paths excluded from sums; no queue or portfolio competition."}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--ceiling", type=float, default=.99)
    p.add_argument("--latency", type=float, default=1)
    p.add_argument("--depth-fraction", type=float, default=1)
    p.add_argument("--slippage", type=float, default=0)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.ceiling, a.latency, a.depth_fraction, a.slippage)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))

"""Measure fee-adjusted complementary book quotes with delayed rechecks."""
import argparse
import json
import sqlite3
import time
from itertools import groupby
from pathlib import Path

from .models import Snapshot, fill_fee


def quote(snapshot, quantity):
    if quantity < max(snapshot.min_up, snapshot.min_down):
        return None
    legs = []
    for book in (snapshot.up, snapshot.down):
        filled, _, levels = book_quote(book, quantity)
        if filled < quantity-1e-9:
            return None
        notional = sum(p*q for p, q in levels)
        legs.append(notional+fill_fee(levels, snapshot.fee_rate))
    return legs


def book_quote(book, quantity):
    remaining = quantity
    levels = []
    for level in book.asks:
        take = min(remaining, level.size)
        if take > 0:
            levels.append((level.price, take))
            remaining -= take
        if remaining <= 1e-9:
            break
    return quantity-remaining, sum(p*q for p,q in levels), levels


def inspect(history, quantity=5, budget=5, latency=2, max_gap=15):
    if quantity <= 0 or budget <= 0 or latency <= 0 or max_gap <= 0:
        raise ValueError("Positive parameters required")
    rows = sorted(history, key=lambda s: s.ts)
    signal = None
    for s in rows:
        costs = quote(s, quantity)
        if costs is None or sum(costs) > budget or sum(costs) >= quantity-1e-9:
            continue
        if signal is None:
            signal = (s, costs)
        break
    if signal is None:
        return {"status": "no_quote"}
    first, costs = signal
    result = {"market": first.market, "coin": first.coin, "signal_ts": first.ts,
              "quoted_margin": quantity-sum(costs)}
    later = next((s for s in rows if s.ts >= first.ts+latency), None)
    if later is None or later.ts-first.ts-latency > max_gap:
        return {**result, "status": "delayed_quote_missing"}
    delayed = quote(later, quantity)
    if delayed is None or sum(delayed) > budget or sum(delayed) >= quantity-1e-9:
        return {**result, "status": "quote_not_retained"}
    return {**result, "status": "delayed_quote_retained",
            "delayed_margin": quantity-sum(delayed), "delayed_ts": later.ts}


def run(path, hours=6, quantity=5, budget=5, latency=2, max_gap=15):
    if hours <= 0:
        raise ValueError("Hours must be positive")
    now = time.time()
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        cursor = db.execute("""SELECT market,payload FROM snapshots
            WHERE ts>=? AND ts<=? ORDER BY market,ts""", (now-hours*3600, now))
        records = []
        for _, group in groupby(cursor, key=lambda r: r[0]):
            record = inspect((Snapshot.parse(json.loads(p)) for _,p in group),
                             quantity, budget, latency, max_gap)
            records.append(record)
    from collections import Counter
    return {"as_of": now, "hours": hours, "quantity": quantity, "budget": budget,
            "latency": latency, "counts": dict(Counter(r["status"] for r in records)),
            "signals": [r for r in records if r["status"] != "no_quote"],
            "warning": "Quote diagnostic only. Two legs are not atomic. No queue, "
                       "legging risk, portfolio competition or realized P&L is modeled."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=6)
    p.add_argument("--quantity", type=float, default=5)
    p.add_argument("--budget", type=float, default=5)
    p.add_argument("--latency", type=float, default=2)
    p.add_argument("--max-gap", type=float, default=15)
    p.add_argument("--output", default="reports/pair-quote-audit.json")
    a = p.parse_args()
    result = run(a.db, a.hours, a.quantity, a.budget, a.latency, a.max_gap)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result["counts"]))


if __name__ == "__main__":
    main()

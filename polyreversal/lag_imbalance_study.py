"""Fixed-time exploratory lag and book-imbalance markouts on recorded books."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .models import Snapshot, fill_fee
from .reference_audit import spot


def execution(book, quantity, rate, buy):
    levels = book.asks if buy else book.bids
    remaining, fills = quantity, []
    for level in levels:
        take = min(remaining, level.size)
        if take > 0:
            fills.append((level.price, take))
            remaining -= take
        if remaining <= 1e-9:
            break
    if remaining > 1e-9:
        return None
    value = sum(p*q for p,q in fills)
    charge = fill_fee(fills, rate)
    return value+charge if buy else value-charge


def midpoint(s):
    if not s.up.bids or not s.up.asks or s.up.bids[0].price > s.up.asks[0].price:
        return None
    return (s.up.bids[0].price+s.up.asks[0].price)/2


def evaluate(db, cutoff):
    series = {}
    for coin, ts, price in db.execute("""SELECT coin,ts,price FROM reference_prices
            WHERE source='binance_spot' AND ts<=? ORDER BY coin,ts""", (cutoff,)):
        t, p = series.setdefault(coin, ([], []))
        t.append(ts)
        p.append(price)
    rows = []
    missing = 0
    for market, coin, start, end in db.execute("""SELECT id,json_extract(payload,'$.coin'),
            json_extract(payload,'$.start'),json_extract(payload,'$.end') FROM markets
            WHERE json_extract(payload,'$.end')<=?""", (cutoff,)):
        if not start or not end or coin not in series:
            missing += 1
            continue
        def observation(target):
            found = db.execute("""SELECT payload FROM snapshots WHERE market=? AND ts>=? AND ts<=?
                ORDER BY ts LIMIT 1""", (market, target, min(target+15, end-1))).fetchone()
            return Snapshot.parse(json.loads(found[0])) if found else None
        s = observation(start+300)
        if not s:
            missing += 1
            continue
        t, p = series[coin]
        current, past = spot(t, p, s.ts), spot(t, p, s.ts-30)
        mid = midpoint(s)
        if current is None or past is None or mid is None:
            missing += 1
            continue
        entry, after = observation(s.ts+2), observation(s.ts+32)
        up_bid = sum(x.size for x in s.up.bids[:3])
        up_ask = sum(x.size for x in s.up.asks[:3])
        imbalance = (up_bid-up_ask)/(up_bid+up_ask) if up_bid+up_ask else 0
        direction = (current > past)-(current < past)
        for rule, sign in (("external_momentum", direction), ("external_reversal", -direction),
                           ("book_imbalance", (imbalance > .2)-(imbalance < -.2))):
            if not sign:
                continue
            side = "UP" if sign > 0 else "DOWN"
            quantity = max(s.minimum(side), entry.minimum(side) if entry else 0,
                           after.minimum(side) if after else 0)
            cost = execution(entry.book(side), quantity, entry.fee_rate, True) if entry else None
            proceeds = execution(after.book(side), quantity, after.fee_rate, False) if after else None
            # One isolated minimum-size trade must fit the starting exposure cap.
            if cost is None or proceeds is None or cost > 5:
                pnl = None
            else:
                pnl = proceeds-cost
            rows.append({"market": market, "coin": coin, "rule": rule, "signal_ts": s.ts,
                         "side": side, "reference_return_30s": current/past-1,
                         "imbalance": imbalance, "mid_change": midpoint(after)-mid if after and midpoint(after) is not None else None,
                         "isolated_net_markout": pnl})
    summary = {}
    for rule in ("external_momentum", "external_reversal", "book_imbalance"):
        rs = [r for r in rows if r["rule"] == rule]
        pnls = [r["isolated_net_markout"] for r in rs if r["isolated_net_markout"] is not None]
        summary[rule] = {"signals": len(rs), "executable_isolated": len(pnls),
                        "missing_or_over_budget": len(rs)-len(pnls),
                        "isolated_net_sum": sum(pnls) if pnls else None}
    return {"cutoff": cutoff, "evidence": "EXPLORATORY", "missing_markets": missing,
            "summary": summary, "records": rows,
            "warning": "Binance proxy, exchange timestamps, isolated round-trip markouts with 2s latency, "
                       "30s holding and displayed depth. No shared portfolio or proof of fills."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", required=True)
    p.add_argument("--cutoff", type=float, required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        result = evaluate(db, a.cutoff)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()

"""Fixed-rule directional paper portfolios on recorded books, held to settlement."""
import argparse
import json
import math
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from heapq import heappop, heappush
from pathlib import Path

from .complement_ioc_study import ioc_fills
from .models import Snapshot, fee, fill_fee
from .reference_audit import spot, twap
from .twap_forecast import forecast

RULES = ("probability", "external_momentum", "external_reversal", "book_imbalance")


def simulate(candidates, latency=2, depth=1, cutoff=None):
    queue, serial = [], 0
    def push(ts, kind, data):
        nonlocal serial
        serial += 1
        heappush(queue, (ts, serial, kind, data))
    for c in candidates:
        push(c["signal"].ts, "signal", c)
    cash, peak, dd = 25., 25., 0.
    positions, daily, counts, trades, day_open = {}, Counter(), Counter(), [], {}
    fees = 0.
    by_coin = Counter()
    last_ts = queue[0][0] if queue else None
    first_ts = last_ts
    capital_seconds = 0.
    while queue:
        ts, _, kind, c = heappop(queue)
        if cutoff is not None and ts > cutoff:
            break
        capital_seconds += (ts-last_ts)*sum(p["cost"]+p.get("reserved", 0) for p in positions.values())
        last_ts = ts
        day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
        equity = cash+sum(p["cost"] for p in positions.values())
        day_open.setdefault(day, equity)
        market = c["signal"].market if kind != "settle" else c[0]
        if kind == "signal":
            counts["signals"] += 1
            s, side = c["signal"], c["side"]
            levels = s.book(side).asks
            if not levels:
                counts["no_ask"] += 1
                continue
            limit = min(.999, levels[0].price+.01)
            unit = limit+s.fee_rate/4
            qty = math.floor(100*min(.08*equity/unit, .20*equity/unit))/100
            if qty < s.minimum(side):
                counts["minimum_size"] += 1
                continue
            reserve = qty*unit
            pending = sum(p.get("reserved", 0) for p in positions.values())
            if len(positions) >= 2 or cash-max(10, .4*equity)-pending < reserve or daily[day] <= -.08*day_open[day]:
                counts["risk_rejected"] += 1
                continue
            positions[market] = {"cost": 0., "reserved": reserve}
            push(ts+latency, "execute", {**c, "quantity": qty, "limit": limit})
        elif kind == "execute":
            x = c["execution"]
            if not x or x.ts < ts or x.ts > ts+15 or x.ts >= c["signal"].end:
                counts["censored"] += 1
                continue
            if x.minimum(c["side"]) > c["quantity"]:
                counts["minimum_changed"] += 1
                del positions[market]
                continue
            fills = ioc_fills(x.book(c["side"]), c["quantity"], c["limit"], depth)
            charge = fill_fee(fills, x.fee_rate)
            qty = sum(q for _,q in fills)
            cost = sum(p*q for p,q in fills)+charge
            if cost > positions[market]["reserved"]+1e-8:
                raise ValueError("Execution exceeds reserved funds")
            if not qty:
                counts["unfilled"] += 1
                del positions[market]
                continue
            counts["fills"] += 1
            fees += charge
            if qty < c["quantity"]-1e-9:
                counts["partial"] += 1
            cash -= cost
            positions[market] = {"cost": cost, "reserved": 0.}
            if c["resolved"] is not None and c["outcome"] in ("UP", "DOWN"):
                payout = qty if c["side"] == c["outcome"] else 0
                push(max(c["signal"].end+60, c["resolved"], x.ts), "settle",
                     (market, cost, payout, c["signal"].coin))
            else:
                counts["unresolved"] += 1
        else:
            market, cost, payout, coin = c
            cash += payout
            del positions[market]
            pnl = payout-cost
            daily[day] += pnl
            trades.append(pnl)
            by_coin[coin] += pnl
        equity = cash+sum(p["cost"] for p in positions.values())
        peak = max(peak, equity)
        dd = max(dd, peak-equity)
    if cutoff is not None and last_ts is not None and cutoff > last_ts:
        capital_seconds += (cutoff-last_ts)*sum(p["cost"]+p.get("reserved", 0) for p in positions.values())
    duration = cutoff-first_ts if cutoff is not None and first_ts is not None else None
    gross_win = sum(p for p in trades if p > 0)
    gross_loss = -sum(p for p in trades if p < 0)
    return {"starting": 25, "ending_cost_basis": cash+sum(p["cost"] for p in positions.values()),
            "realized_pnl": sum(trades), "closed": len(trades), "counts": dict(counts),
            "open_or_censored": len(positions), "max_cost_basis_drawdown": dd,
            "total_fees": fees, "wins": sum(p > 0 for p in trades),
            "profit_factor": gross_win/gross_loss if gross_loss else None,
            "capital_utilization": capital_seconds/(25*duration) if duration and duration > 0 else None,
            "by_coin": dict(by_coin),
            "average_win": sum(p for p in trades if p > 0)/sum(p > 0 for p in trades) if any(p > 0 for p in trades) else None,
            "average_loss": sum(p for p in trades if p < 0)/sum(p < 0 for p in trades) if any(p < 0 for p in trades) else None,
            "daily_realized": dict(daily)}


def run(path, cutoff):
    candidates = {r: [] for r in RULES}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        series = {}
        for coin, ts, price in db.execute("""SELECT coin,ts,price FROM reference_prices
            WHERE source='binance_spot' AND ts<=? ORDER BY coin,ts""", (cutoff,)):
            t, p = series.setdefault(coin, ([], []))
            t.append(ts)
            p.append(price)
        markets = db.execute("""SELECT id,json_extract(payload,'$.coin'),json_extract(payload,'$.start'),
            json_extract(payload,'$.end'),outcome,resolved_at FROM markets
            WHERE json_extract(payload,'$.end')<=?""", (cutoff,)).fetchall()
        for market, coin, start, end, outcome, resolved in markets:
            if start is None or end is None:
                continue
            def observation(ts):
                r = db.execute("""SELECT payload FROM snapshots WHERE market=? AND ts>=? AND ts<=?
                    ORDER BY ts LIMIT 1""", (market, ts, min(ts+15, end-1, cutoff))).fetchone()
                return Snapshot.parse(json.loads(r[0])) if r else None
            s = observation(start+300)
            if not s:
                continue
            signals = {}
            ub = sum(v.size for v in s.up.bids[:3])
            ua = sum(v.size for v in s.up.asks[:3])
            imbalance = (ub-ua)/(ub+ua) if ub+ua else 0
            if abs(imbalance) > .2:
                signals["book_imbalance"] = "UP" if imbalance > 0 else "DOWN"
            if coin in series:
                t, p = series[coin]
                now, past = spot(t, p, s.ts), spot(t, p, s.ts-30)
                if now is not None and past is not None and now != past:
                    signals["external_momentum"] = "UP" if now > past else "DOWN"
                    signals["external_reversal"] = "DOWN" if now > past else "UP"
                opening = twap(t, p, start)
                prob = forecast(t, p, s.ts, end, opening) if opening else None
                if prob is not None:
                    edges = []
                    for side, probability in (("UP", prob), ("DOWN", 1-prob)):
                        if s.book(side).asks:
                            ask = s.book(side).asks[0].price
                            edges.append((probability-ask-fee(1, ask, s.fee_rate), side))
                    if edges and max(edges)[0] >= .02:
                        signals["probability"] = max(edges)[1]
            executions = {latency: observation(s.ts+latency) for latency in (2, 5)}
            for rule, side in signals.items():
                candidates[rule].append({"signal": s, "side": side, "executions": executions,
                    "outcome": outcome, "resolved": resolved if resolved and resolved<=cutoff else None})
    results = {}
    for rule, records in candidates.items():
        results[rule] = {}
        for name, latency, depth in (("base", 2, 1), ("conservative", 5, .5)):
            results[rule][name] = simulate([{**r, "execution": r["executions"][latency]} for r in records],
                                           latency, depth, cutoff)
    return {"cutoff": cutoff, "evidence": "EXPLORATORY", "strategies": results,
            "warning": "Directional hold-to-settlement policies, one signal per market. "
                       "Binance proxy, sampled IOC depth, 1 cent limit buffer, fees and shared capital. "
                       "No actual execution or independent validation."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", required=True)
    p.add_argument("--cutoff", type=float, required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.cutoff)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Non-atomic complementary IOC paper replay with a shared $25 cash ledger."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from heapq import heappop, heappush
from itertools import groupby
from pathlib import Path

from .models import Snapshot, fill_fee
from .target_selection import buy_cost


def ioc_fills(book, quantity, limit, depth):
    fills = []
    left = quantity
    for level in book.asks:
        if level.price > limit+1e-9:
            break
        q = min(left, level.size*depth)
        if q > 0:
            fills.append((level.price, q))
            left -= q
        if left <= 1e-9:
            break
    return fills


def ioc(book, quantity, limit, rate, depth):
    fills = ioc_fills(book, quantity, limit, depth)
    return sum(q for _,q in fills), sum(p*q for p,q in fills)+fill_fee(fills, rate)


def replay(groups, latency=2, depth=1., ceiling=.99, cutoff=None):
    if latency < 0 or not 0 < depth <= 1 or not 0 < ceiling < 1:
        raise ValueError("Invalid execution settings")
    queue = []
    serial = 0
    counts = Counter()
    def push(ts, kind, data):
        nonlocal serial
        serial += 1
        heappush(queue, (ts, serial, kind, data))
    for history, outcome, resolved in groups:
        for i, s in enumerate(history):
            qty = max(s.min_up, s.min_down)
            if not s.up.asks or not s.down.asks:
                continue
            limits = (s.up.asks[0].price, s.down.asks[0].price)
            quotes = [buy_cost(s.book(side), qty, limit, s.fee_rate)
                      for side,limit in zip(("UP","DOWN"), limits)]
            if any(v is None for v in quotes) or sum(quotes) > qty*ceiling:
                continue
            push(s.ts, "signal", (s, qty, limits, sum(quotes), history[i+1:], outcome, resolved))
            break
    cash = 25.
    positions = {}
    closed = []
    daily, day_open = Counter(), {}
    peak = equity = 25.
    drawdown = 0.
    while queue:
        ts, _, kind, data = heappop(queue)
        if cutoff is not None and ts > cutoff:
            break
        day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
        equity = cash+sum(p["cost"] for p in positions.values())
        day_open.setdefault(day, equity)
        if kind == "signal":
            s, qty, limits, cost, tail, outcome, resolved = data
            counts["signals"] += 1
            # Reserve a fee upper bound for both IOC orders.
            reserve = qty*(sum(limits)+s.fee_rate/2)
            pending = sum(p.get("reserved", 0) for p in positions.values())
            if len(positions) >= 2 or reserve > equity*.20 or cash-max(10, equity*.40)-pending < reserve or daily[day] <= -day_open[day]*.08:
                counts["risk_rejected"] += 1
                continue
            positions[s.market] = {"cost": 0., "reserved": reserve}
            execution = next((x for x in tail if x.ts >= ts+latency), None)
            if not execution or execution.ts > ts+latency+15 or execution.ts >= s.end:
                counts["censored"] += 1
                # Unknown execution remains reserved through the evaluation.
                continue
            push(execution.ts, "execute", (s, execution, qty, limits, outcome, resolved))
        elif kind == "execute":
            s, x, qty, limits, outcome, resolved = data
            fills = [ioc(x.book(side), qty, limit, x.fee_rate, depth)
                     for side,limit in zip(("UP","DOWN"), limits)]
            cost = sum(c for _,c in fills)
            if cost > positions[s.market]["reserved"]+1e-8:
                raise ValueError("Execution exceeds reservation")
            cash -= cost
            positions[s.market] = {"cost": cost, "reserved": 0.}
            full = all(q >= qty-1e-9 for q,_ in fills)
            counts["paired_full" if full else "partial_or_single" if cost else "unfilled"] += 1
            if not cost:
                del positions[s.market]
                continue
            if outcome in ("UP","DOWN") and resolved is not None:
                payout = fills[0 if outcome == "UP" else 1][0]
                push(max(s.end+60, resolved, ts), "settle", (s.market, cost, payout))
            else:
                counts["unresolved"] += 1
        else:
            market, cost, payout = data
            cash += payout
            del positions[market]
            pnl = payout-cost
            daily[day] += pnl
            closed.append(pnl)
        equity = cash+sum(p["cost"] for p in positions.values())
        peak = max(peak, equity)
        drawdown = max(drawdown, peak-equity)
    return {"starting": 25, "ending_cost_basis": cash+sum(p["cost"] for p in positions.values()),
            "realized_pnl": sum(closed), "closed": len(closed), "counts": dict(counts),
            "open_or_censored": len(positions), "max_cost_basis_drawdown": drawdown,
            "daily_realized": dict(daily)}


def compact_history(rows, ceiling=.99):
    """Retain only the first qualifying quote and its execution window."""
    kept = []
    for row in rows:
        s = Snapshot.parse(json.loads(row[1]))
        if kept:
            if s.ts <= kept[0].ts+20:
                kept.append(s)
            else:
                break
        elif s.up.asks and s.down.asks:
            qty = max(s.min_up, s.min_down)
            costs = [buy_cost(s.book(side), qty, s.book(side).asks[0].price, s.fee_rate)
                     for side in ("UP", "DOWN")]
            if all(c is not None for c in costs) and sum(costs) <= qty*ceiling:
                kept.append(s)
    return kept


def run(path, cutoff, start=0.):
    if not 0 <= start < cutoff:
        raise ValueError("Expected a start before the cutoff")
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        groups = []
        markets_inspected = 0
        rows = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE s.ts>=? AND s.ts<=?
                AND json_extract(m.payload,'$.start')>=? AND json_extract(m.payload,'$.end')<=?
            ORDER BY s.market,s.ts""", (start,cutoff,start,cutoff))
        for _, group in groupby(rows, lambda r:r[0]):
            markets_inspected += 1
            first = next(group)
            from itertools import chain
            history = compact_history(chain((first,), group))
            if history:
                groups.append((history, first[2], first[3] if first[3] and first[3]<=cutoff else None))
        return {"start": start, "cutoff": cutoff, "evidence": "EXPLORATORY",
                "markets_inspected": markets_inspected, "qualifying_markets": len(groups),
                "base": replay(groups, cutoff=cutoff), "conservative": replay(groups, latency=5, depth=.5, cutoff=cutoff),
                "warning": "Snapshot IOC estimates, independent legs and cost-basis accounting. "
                           "Censored execution remains reserved. No queue priority or live fills verified."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", required=True)
    p.add_argument("--cutoff", type=float, required=True)
    p.add_argument("--start", type=float, default=0.)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.cutoff, a.start)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

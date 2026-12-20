"""Research fee-aware hedge targets chosen at the first eligible signal."""
import argparse
import json
import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .models import Snapshot, fee, fill_fee, max_buy_price, opposite
from .liquidity import LiquidityLedger
from .opportunity_audit import first_signal
from .simulator import Config

TARGETS = (.80, .90, .97)


def buy_cost(book, quantity, limit, rate):
    """All-in cost of a full displayed-depth fill, or None."""
    remaining, levels = quantity, []
    for level in book.asks:
        if level.price > limit+1e-9:
            break
        take = min(remaining, level.size)
        if take > 0:
            levels.append((level.price, take))
            remaining -= take
        if remaining <= 1e-9:
            break
    if remaining > 1e-9 or not levels:
        return None
    return sum(p*q for p,q in levels)+fill_fee(levels, rate)


def signal_features(history, index, side, config):
    s = history[index]
    price = s.book(side).asks[0].price
    other = s.book(opposite(side)).asks
    limit = max_buy_price(.90-price-fee(1, price, s.fee_rate), s.fee_rate)
    gap = other[0].price-limit if other else 1.0
    past = next((x for x in history[:index] if x.ts >= s.ts-30
                 and x.book(opposite(side)).asks), None)
    momentum = (other[0].price-past.book(opposite(side)).asks[0].price
                if other and past else 0.0)
    return (int(gap > .15)+int(gap > .30), int(momentum > .02)-int(momentum < -.02))


def partial_hedge_reward(history, entry_index, side, quantity, cost, target, outcome, config):
    """Replay delayed IOC hedge attempts, retaining any unhedged shares to settlement."""
    entry = history[entry_index]
    other = opposite(side)
    ledger = LiquidityLedger()
    hedged = hedge_cost = 0.0
    k = entry_index+1
    deadline = min(entry.ts+config.max_wait, entry.end)
    while k < len(history) and history[k].ts < deadline:
        signal = history[k]
        ledger.observe(signal.market, other, signal.book(other))
        remaining = quantity-hedged
        if remaining < signal.minimum(other)-1e-9:
            break
        limit = max_buy_price(target-cost/quantity, signal.fee_rate)
        asks = signal.book(other).asks
        if signal.ts < entry.ts+config.latency or not asks or asks[0].price > limit:
            k += 1
            continue
        j = next((j for j in range(k+1, len(history))
                  if history[j].ts >= signal.ts+config.latency), None)
        if (j is None or history[j].ts >= deadline
                or history[j].ts-signal.ts-config.latency > config.max_age):
            k += 1
            continue
        for observed in history[k+1:j+1]:
            ledger.observe(observed.market, other, observed.book(other))
        execution = history[j]
        # Recheck the all-in cap against the execution-time fee schedule.
        cap = min(limit, max_buy_price(target-cost/quantity, execution.fee_rate))
        if remaining >= execution.minimum(other)-1e-9:
            q, value, fills = ledger.quote(execution.market, other, execution.book(other), remaining, cap)
            if q > 0:
                ledger.commit(execution.market, other, fills)
                hedged += q
                hedge_cost += value+fill_fee(fills, execution.fee_rate)
        if quantity-hedged <= 1e-9:
            break
        k = j+1
    payout = hedged + (quantity-hedged if outcome == side else 0.0)
    return payout-cost-hedge_cost


def label(history, outcome, available, config=Config(), max_gap=15, partial_hedges=False):
    """First signal, full-fill-only entry and first executable hedge for each target."""
    if max_gap <= 0:
        raise ValueError("max_gap must be positive")
    history = sorted(history, key=lambda s: s.ts)
    i = first_signal(history, config)
    if i is None or outcome not in ("UP", "DOWN") or available is None:
        return None
    s = history[i]
    if available < s.end:
        return None
    tail = history[i:]
    if max([s.end-tail[-1].ts]+[b.ts-a.ts for a,b in zip(tail, tail[1:])]) > max_gap:
        return None
    price, side = min((s.book(k).asks[0].price, k) for k in ("UP", "DOWN")
                      if s.book(k).asks and s.book(k).asks[0].price <= config.entry)
    features = signal_features(history, i, side, config)
    unit = price+fee(1, price, s.fee_rate)
    quantity = math.floor(min(config.initial_budget/unit,
                              config.max_exposure/(max(TARGETS)+s.fee_rate/2))*100+1e-9)/100
    pnl = dict.fromkeys(TARGETS, 0.0)
    row = {"market": s.market, "coin": s.coin, "ts": s.ts,
           "available": max(available, s.end+config.settlement_delay), "features": features,
           "filled": False, "pnl": pnl}
    j = next((j for j in range(i+1, len(history)) if history[j].ts >= s.ts+config.latency), None)
    if j is None or history[j].ts-s.ts-config.latency > config.max_age:
        return row
    entry = history[j]
    if quantity < max(entry.minimum(side), entry.minimum(opposite(side))):
        return row
    cost = buy_cost(entry.book(side), quantity, price, entry.fee_rate)
    if cost is None:
        return row
    row["filled"] = True
    for target in TARGETS:
        if partial_hedges:
            pnl[target] = partial_hedge_reward(history, j, side, quantity, cost, target, outcome, config)
            continue
        reward = quantity if outcome == side else 0.0
        next_signal = entry.ts+config.latency
        for k in range(j+1, len(history)):
            later = history[k]
            if later.ts >= min(entry.ts+config.max_wait, s.end):
                break
            if later.ts < next_signal:
                continue
            limit = max_buy_price(target-cost/quantity, later.fee_rate)
            if quantity < later.minimum(opposite(side)):
                continue
            quoted = buy_cost(later.book(opposite(side)), quantity, limit, later.fee_rate)
            if quoted is None:
                continue
            execution = next((x for x in history[k+1:] if x.ts >= later.ts+config.latency), None)
            if execution is None or execution.ts >= s.end or execution.ts-later.ts-config.latency > config.max_age:
                continue
            next_signal = execution.ts+config.latency
            if quantity < execution.minimum(opposite(side)):
                continue
            hedge = buy_cost(execution.book(opposite(side)), quantity, limit, execution.fee_rate)
            if hedge is not None and cost+hedge <= quantity*target+1e-8:
                reward = quantity-hedge
                break
        pnl[target] = reward-cost
    return row


def evaluate(rows, prior=30):
    if prior < 1:
        raise ValueError("prior must be positive")
    first = {}
    for r in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        if r["available"] <= r["ts"]:
            raise ValueError("Labels must follow signals")
        first.setdefault(r["market"], r)
    rows = list(first.values())
    pending = sorted(rows, key=lambda r: r["available"])
    totals = dict.fromkeys(TARGETS, 0.0)
    groups = defaultdict(lambda: [0, dict.fromkeys(TARGETS, 0.0)])
    count = cursor = eligible = selected = 0
    fixed = dict.fromkeys(TARGETS, 0.0)
    policy = 0.0
    choices = defaultdict(int)
    for row in rows:
        while cursor < len(pending) and pending[cursor]["available"] <= row["ts"]:
            old = pending[cursor]
            if old["ts"] >= row["ts"]:
                raise ValueError("Noncausal label")
            group = groups[tuple(old["features"])]
            group[0] += 1
            for target in TARGETS:
                totals[target] += old["pnl"][target]
                group[1][target] += old["pnl"][target]
            count += 1
            cursor += 1
        if count < prior:
            continue
        n, sums = groups[tuple(row["features"])]
        estimates = {t: (sums[t]+prior*totals[t]/count)/(n+prior) for t in TARGETS}
        target = max(TARGETS, key=lambda t: estimates[t])
        eligible += 1
        for t in TARGETS:
            fixed[t] += row["pnl"][t]
        if estimates[target] > 0:
            selected += 1
            policy += row["pnl"][target]
            choices[str(target)] += 1
        else:
            choices["abstain"] += 1
    return {"signals": len(rows), "warmup_excluded": len(rows)-eligible, "eligible": eligible,
            "selected": selected, "policy_pnl": policy, "fixed_pnl": fixed,
            "choices": dict(choices), "policy_per_eligible": policy/eligible if eligible else None,
            "warning": "Causal isolated full-fill simulations with fixed targets. Missing paths "
                       "are excluded. Portfolio competition and queue position are unverified."}


def collect(path, max_gap=15, partial_hedges=False):
    records = []
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IS NOT NULL AND m.resolved_at IS NOT NULL
            ORDER BY s.market,s.ts""")
        for _, group in groupby(rows, lambda r: r[0]):
            group = list(group)
            record = label([Snapshot.parse(json.loads(r[1])) for r in group],
                           group[0][2], group[0][3], max_gap=max_gap, partial_hedges=partial_hedges)
            if record:
                records.append(record)
    return records


def run(path, max_gap=15, partial_hedges=False):
    return evaluate(collect(path, max_gap, partial_hedges))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--max-gap", type=float, default=15)
    p.add_argument("--compare-partial", action="store_true")
    a = p.parse_args()
    result = run(a.db, a.max_gap)
    if a.compare_partial:
        result = {"full_depth": result, "partial_hedge_ioc": run(a.db, a.max_gap, True),
                  "warning": "Isolated hypothetical IOC hedges; missing paths and entry partials excluded."}
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

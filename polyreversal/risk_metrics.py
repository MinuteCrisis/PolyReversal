"""Descriptive portfolio risk diagnostics from settled trades and exposure intervals."""
import argparse
import json
import random
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def liquidation_drawdown(starting, trades, open_positions, snapshots, end, max_age=15):
    """Mark a recorded paper ledger to displayed bids, with fees and depth.

    Missing or stale books and legacy fills make the full drawdown unverified.
    The result excludes hypothetical market impact beyond displayed depth.
    """
    from .models import fill_fee
    if starting <= 0 or max_age < 0:
        raise ValueError("Invalid balance or maximum book age")
    events, problems = [], set()
    for trade in list(trades)+list(open_positions):
        fills = trade.get("fills", [])
        if not fills:
            problems.add("missing_fill_details")
            continue
        flow = 0.0
        for f in fills:
            if f["action"] not in ("buy", "sell"):
                raise ValueError("Unknown fill action")
            amount = (-f["notional"] if f["action"] == "buy" else f["notional"])-f["fee"]
            flow += amount
            events.append((f["ts"], 1, trade["market"], (f, amount)))
        if "pnl" in trade:
            completed = next((x["ts"] for x in reversed(trade.get("timeline", []))
                              if x["state"] == "COMPLETED"), None)
            if completed is None or completed < max(f["ts"] for f in fills):
                problems.add("invalid_completion_time")
            else:
                events.append((completed, 2, trade["market"], trade["pnl"]-flow))
    for s in snapshots:
        if s.ts <= end:
            events.append((s.ts, 0, s.market, s))
    events.append((end, 3, "", None))
    cash, peak, drawdown, last = starting, starting, 0.0, starting
    ending = None
    books, inventory = {}, defaultdict(lambda: defaultdict(float))
    for ts, kind, market, value in sorted(events, key=lambda e: e[:3]):
        if ts > end:
            continue
        if kind == 0:
            books[market] = value
        elif kind == 1:
            f, amount = value
            cash += amount
            inventory[market][f["side"]] += f["quantity"] * (1 if f["action"] == "buy" else -1)
        elif kind == 2:
            cash += value
            inventory.pop(market, None)
        marked = cash
        valid = True
        for m, sides in inventory.items():
            for side, qty in sides.items():
                if qty <= 1e-9:
                    continue
                book = books.get(m)
                if book is None or ts-book.ts > max_age:
                    problems.add("missing_or_stale_book")
                    valid = False
                    continue
                remaining, fills = qty, []
                for level in book.book(side).bids:
                    take = min(remaining, level.size)
                    fills.append((level.price, take))
                    remaining -= take
                    if remaining <= 1e-9:
                        break
                if remaining > 1e-9:
                    problems.add("insufficient_bid_depth")
                    valid = False
                marked += sum(p*q for p, q in fills)-fill_fee(fills, book.fee_rate)
        if valid:
            last = marked
            peak = max(peak, marked)
            drawdown = max(drawdown, peak-marked)
            if kind == 3:
                ending = marked
    return {"status": "incomplete" if problems else "measured_on_recorded_books",
            "max_observed_liquidation_drawdown": drawdown,
            "last_valid_liquidation_equity": last, "ending_liquidation_equity": ending, "cash": cash,
            "limitations": sorted(problems),
            "note": "Displayed bid-depth liquidation, taker fees, no extra slippage or merge credit."}


def utilization(intervals, start, end, balance=25):
    """Time-weighted capital at risk; overlapping positions are summed."""
    if end <= start or balance <= 0:
        raise ValueError("Invalid reporting window or balance")
    events = []
    for a, b, amount in intervals:
        if b < a or amount < 0:
            raise ValueError("Invalid exposure interval")
        a, b = max(a, start), min(b, end)
        if b > a:
            events.extend(((a, amount), (b, -amount)))
    active = area = peak = 0.0
    last = start
    for ts, change in sorted(events):
        area += active*(ts-last)
        active += change
        peak = max(peak, active)
        last = ts
    area += active*(end-last)
    return {"average_capital": area/(end-start), "fraction_of_starting_balance": area/((end-start)*balance),
            "peak_capital": peak}


def ruin_bootstrap(daily, balance=25, floor=5, days=30, simulations=5000, seed=7):
    """Resample complete daily dollar P&Ls. Conditional scenario estimate only."""
    if balance <= 0 or not 0 <= floor < balance or days < 1 or simulations < 1:
        raise ValueError("Invalid bootstrap settings")
    if len(daily) < 5:
        return {"status": "insufficient_days", "observed_days": len(daily), "minimum_days": 5}
    rng = random.Random(seed)
    hits = 0
    for _ in range(simulations):
        equity = balance
        for _ in range(days):
            equity += rng.choice(daily)
            if equity <= floor:
                hits += 1
                break
    return {"status": "scenario_estimate", "observed_days": len(daily), "horizon_days": days,
            "floor": floor, "simulations": simulations, "estimated_probability": hits/simulations,
            "warning": "Independent daily resampling ignores regime changes and intraday ruin."}


def daily_series(trades, start, end):
    """Include zero-trade UTC calendar days in the observed window."""
    if end < start:
        raise ValueError("Invalid window")
    first, last = int(start//86400), int(end//86400)
    values = defaultdict(float)
    for ts, pnl in trades:
        if not start <= ts <= end:
            raise ValueError("Trade outside window")
        values[int(ts//86400)] += pnl
    return [values[d] for d in range(first, last+1)]


def paper_risk(report, policy="baseline", floor=5):
    """Read persisted portfolio results. Exposure uses first-leg cost until completion."""
    model = report["models"][policy]
    start, end = report["started"], report["updated"]
    trades = model["trade_details"]
    realized = []
    intervals = []
    for trade in trades:
        timeline = trade["timeline"]
        finish = next((x["ts"] for x in reversed(timeline) if x["state"] == "COMPLETED"), None)
        opened = next((x["ts"] for x in timeline if x["state"] == "WAITING_FOR_REVERSAL"), None)
        if finish is not None and start <= finish <= end:
            realized.append((finish, trade["pnl"]))
            if opened is not None:
                intervals.append((opened, finish, trade["first_leg_cost"]))
    for pos in model["open_positions"]:
        if pos["original_qty"] > 0:
            intervals.append((max(start, pos["opened"]), end,
                              pos["cost"]*pos["qty"]/pos["original_qty"]+pos["hedge_cost"]))
    daily = daily_series(realized, start, end)
    balance = model["starting"]
    return {"policy": policy, "start": start, "end": end, "calendar_daily_pnl": daily,
            "ruin": ruin_bootstrap(daily, balance, floor),
            "utilization": utilization(intervals, start, end, balance) if end > start else None,
            "warning": "Utilization is approximate: closed positions use first-leg cost until completion; "
                       "partial sales and hedge timing are not reconstructed. Daily bootstrap includes partial days."}


def main():
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", help="JSON with start, end, trades as [timestamp,pnl], optional intervals")
    group.add_argument("--db", help="Read the saved bot report from SQLite")
    p.add_argument("--policy", default="baseline")
    p.add_argument("--balance", type=float, default=25)
    p.add_argument("--floor", type=float, default=5)
    a = p.parse_args()
    if a.db:
        with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
            row = db.execute("SELECT value FROM settings WHERE key='bot_report'").fetchone()
        if not row:
            p.error("No saved bot report")
        report = json.loads(row[0])
        if a.policy not in report["models"]:
            p.error("Unknown policy")
        print(json.dumps(paper_risk(report, a.policy, a.floor), indent=2))
        return
    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    daily = daily_series(data["trades"], data["start"], data["end"])
    result = {"calendar_daily_pnl": daily, "ruin": ruin_bootstrap(daily, a.balance, a.floor)}
    if "intervals" in data:
        result["utilization"] = utilization(data["intervals"], data["start"], data["end"], a.balance)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

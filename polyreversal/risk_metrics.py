"""Descriptive portfolio risk diagnostics from settled trades and exposure intervals."""
import argparse
import json
import random
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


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

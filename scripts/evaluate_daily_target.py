"""Evaluate realized calendar-day P&L against the requested paper target."""
import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path


def evaluate_portfolios(report, target=2.0):
    if target <= 0:
        raise ValueError("Target must be positive")
    results = {}
    for name, portfolio in report["portfolios"].items():
        daily = portfolio["daily"]
        values = [v["pnl"] for v in daily.values()]
        results[name] = {"calendar_days":len(values), "net":sum(values),
            "mean":sum(values)/len(values) if values else None,
            "days_meeting_target":sum(v >= target for v in values),
            "losing_days":sum(v < 0 for v in values),
            "zero_trade_days":sum(v["trades"] == 0 for v in daily.values()),
            "all_days_meet_target":bool(values) and all(v >= target for v in values)}
    return {"target":target, "portfolios":results,
            "warning":"Calendar days without observations cannot establish opportunity. "
                      "Historical paper results do not establish future earnings."}


def evaluate(diff, target=2.0):
    if target <= 0:
        raise ValueError("Target must be positive")
    result = {}
    for scenario in ("base", "conservative"):
        daily = defaultdict(float)
        for row in diff["rows"]:
            trade = row[scenario]["trade"]
            if trade:
                completed = trade["timeline"][-1]
                if completed["state"] != "COMPLETED":
                    raise ValueError("Trade has no completion timestamp")
                date = datetime.fromtimestamp(completed["ts"], timezone.utc).date()
                daily[date] += trade["pnl"]
        if not daily:
            result[scenario] = {"status":"no_closed_trades"}
            continue
        day, end = min(daily), max(daily)
        days = []
        while day <= end:
            pnl = daily[day]
            days.append({"date":day.isoformat(), "pnl":pnl, "met_target":pnl >= target})
            day += timedelta(days=1)
        total = sum(d["pnl"] for d in days)
        result[scenario] = {"days":days, "net":total, "mean":total/len(days),
            "days_meeting_target":sum(d["met_target"] for d in days),
            "all_days_meet_target":all(d["met_target"] for d in days)}
    return {"target":target, "scenarios":result,
            "scope":"Realized UTC calendar days from first through last settlement; zero-trade days included. "
                    "Partial coverage and delayed settlement limit interpretation."}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", default="docs/targeted-evidence/conservative-trade-diff.json")
    p.add_argument("--output", default="reports/daily-target.json")
    a = p.parse_args()
    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    result = evaluate_portfolios(data) if "portfolios" in data else evaluate(data)
    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))

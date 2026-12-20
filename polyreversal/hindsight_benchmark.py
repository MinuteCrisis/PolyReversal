"""Hindsight rejection benchmark for isolated first-entry labels."""
import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def evaluate(rows, daily_target=2.0):
    if daily_target < 0:
        raise ValueError("Daily target must be nonnegative")
    first = {}
    for r in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        first.setdefault(r["market"], r)
    days = defaultdict(lambda: {"signals": 0, "winners": 0, "losers": 0,
                                 "gross_wins": 0.0, "gross_losses": 0.0})
    for r in first.values():
        day = datetime.fromtimestamp(r["ts"], timezone.utc).date().isoformat()
        d = days[day]
        pnl = r["pnl"]
        d["signals"] += 1
        d["winners"] += int(pnl > 0)
        d["losers"] += int(pnl < 0)
        d["gross_wins"] += max(0, pnl)
        d["gross_losses"] += min(0, pnl)
    for d in days.values():
        d["baseline_pnl"] = d["gross_wins"]+d["gross_losses"]
        d["perfect_rejection_pnl"] = d["gross_wins"]
        d["break_even_win_rate"] = None
        if d["winners"] and d["losers"]:
            avg_win = d["gross_wins"]/d["winners"]
            avg_loss = -d["gross_losses"]/d["losers"]
            d["break_even_win_rate"] = avg_loss/(avg_win+avg_loss)
    n = len(days)
    baseline = sum(d["baseline_pnl"] for d in days.values())
    losses = -sum(d["gross_losses"] for d in days.values())
    required = max(0, daily_target*n-baseline)
    return {"markets": len(first), "observed_utc_days": n,
            "baseline_pnl": baseline, "daily_target": daily_target,
            "required_loss_dollar_rejection_if_all_winners_kept":
                required/losses if losses else (0.0 if required == 0 else None),
            "perfect_rejection_pnl": sum(d["perfect_rejection_pnl"] for d in days.values()),
            "perfect_rejection_per_observed_day": sum(d["perfect_rejection_pnl"] for d in days.values())/n if n else None,
            "days": dict(sorted(days.items())),
            "warning": "Uses future outcomes to reject losses. This is an upper bound for "
                       "selecting subsets of these fixed-size isolated labels only. It excludes "
                       "capital competition, missing markets and unobserved days. Partial days "
                       "are included. It is not a tradable policy or a portfolio forecast."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(s) for s in Path(a.cache).read_text(encoding="utf-8").splitlines() if s]
    result = evaluate(rows)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k != "days"}, indent=2))


if __name__ == "__main__":
    main()

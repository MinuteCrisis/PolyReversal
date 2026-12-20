"""Historical paper portfolio metrics from a continuous simulator result."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import random


def summarize(result, start, end, coverage_days=None, seed=7, bootstrap=2000):
    """Report realized UTC P&L; coverage_days may exclude days without data.

    The end timestamp is exclusive. Equity drawdown uses the simulator's
    cost-basis equity series, not executable liquidation marks.
    """
    if end <= start or bootstrap < 1:
        raise ValueError("Invalid reporting window or bootstrap count")
    first = datetime.fromtimestamp(start, timezone.utc).date()
    last = datetime.fromtimestamp(end-0.000001, timezone.utc).date()
    dates = []
    day = first
    while day <= last:
        dates.append(day.isoformat())
        day += timedelta(days=1)
    if coverage_days is not None:
        allowed = set(coverage_days)
        dates = [d for d in dates if d in allowed]
    daily = {d: {"pnl": 0.0, "trades": 0} for d in dates}
    checkpoint = result["checkpoint"]
    trades = checkpoint["trades"]
    coins = defaultdict(lambda: {"trades": 0, "wins": 0, "losses": 0, "pnl": 0.0, "fees": 0.0})
    gross_win = gross_loss = fees = 0.0
    pairs = 0
    for trade in trades:
        completed = next((e["ts"] for e in reversed(trade.get("timeline", []))
                          if e["state"] == "COMPLETED"), None)
        if completed is None:
            raise ValueError("Closed trade missing completion timestamp")
        if not start <= completed < end:
            continue
        date = datetime.fromtimestamp(completed, timezone.utc).date().isoformat()
        if date not in daily:
            raise ValueError("Trade outside declared coverage")
        pnl = trade["pnl"]
        charges = sum(f["fee"] for f in trade.get("fills", []))
        fees += charges
        pairs += bool(trade.get("completed_pair"))
        gross_win += max(0, pnl)
        gross_loss += max(0, -pnl)
        daily[date]["pnl"] += pnl
        daily[date]["trades"] += 1
        c = coins[trade["coin"]]
        c["trades"] += 1
        c["wins"] += int(pnl > 0)
        c["losses"] += int(pnl < 0)
        c["pnl"] += pnl
        c["fees"] += charges
    values = [d["pnl"] for d in daily.values()]
    count = sum(d["trades"] for d in daily.values())
    peak = result["starting"]
    drawdown = 0.0
    for ts, equity in checkpoint.get("equity", []):
        if start <= ts < end:
            peak = max(peak, equity)
            drawdown = max(drawdown, peak-equity)
    interval = None
    if len(values) >= 5:
        # Circular blocks retain some adjacent-day dependence.
        rng = random.Random(seed)
        block = min(7, max(2, len(values)//3))
        means = []
        for _ in range(bootstrap):
            sample = []
            while len(sample) < len(values):
                i = rng.randrange(len(values))
                sample.extend(values[(i+j) % len(values)] for j in range(block))
            means.append(sum(sample[:len(values)])/len(values))
        means.sort()
        interval = {"lower_95": means[int(.025*(bootstrap-1))],
                    "upper_95": means[int(.975*(bootstrap-1))],
                    "block_days": block, "replicates": bootstrap}
    return {"start": start, "end": end, "starting_balance": result["starting"],
            "ending_cost_basis_equity": result["ending"], "cash": result["cash"],
            "realized_net_pnl": gross_win-gross_loss,
            "average_daily_realized_pnl": sum(values)/len(values) if values else None,
            "covered_days": len(values), "profitable_days": sum(v > 0 for v in values),
            "losing_days": sum(v < 0 for v in values),
            "zero_trade_days": sum(d["trades"] == 0 for d in daily.values()),
            "worst_day": min(values) if values else None, "closed_trades": count,
            "hedge_completion_rate": pairs/count if count else None,
            "profit_factor": gross_win/gross_loss if gross_loss else None,
            "closed_trade_fees": fees, "by_coin": dict(coins), "daily": daily,
            "max_cost_basis_drawdown": drawdown, "daily_mean_bootstrap_95": interval,
            "open_positions": len(result.get("open_positions", [])),
            "limitations": "Cost-basis drawdown excludes liquidation marks. Bootstrap is descriptive and assumes representative days. "
                           "Fees cover closed trades only. Partial calendar days may bias daily averages."}

"""Separate realized wins, losses and open cost basis in paper portfolios."""
import math


def hedge_economics(trades):
    """Describe the realized economics of completed pairs and other exits."""
    classified = [t for t in trades if isinstance(t.get("completed_pair"), bool)]
    paired = [float(t["pnl"]) for t in classified if t["completed_pair"]]
    other = [float(t["pnl"]) for t in classified if not t["completed_pair"]]
    pair_mean = sum(paired)/len(paired) if paired else None
    other_mean = sum(other)/len(other) if other else None
    threshold = None
    status = "insufficient_classes"
    if pair_mean is not None and other_mean is not None:
        if pair_mean > other_mean:
            threshold = -other_mean/(pair_mean-other_mean)
            status = ("always_nonnegative" if threshold <= 0 else
                      "unreachable" if threshold > 1 else "estimated")
            threshold = max(0, threshold)
        else:
            status = "pair_has_no_higher_mean"
    return {"paired_trades": len(paired), "other_trades": len(other),
            "unclassified_trades": len(trades)-len(classified),
            "mean_pair_pnl": pair_mean, "mean_other_pnl": other_mean,
            "break_even_pair_rate": threshold, "status": status,
            "note": "Descriptive trade averages include recorded fees and exits. "
                    "Changing entry rules or size can change both averages."}


def breakdown(model):
    values = [float(t["pnl"]) for t in model["trade_details"]]
    if not all(math.isfinite(v) for v in values):
        raise ValueError("Non-finite trade P&L")
    wins = [v for v in values if v > 0]
    losses = [v for v in values if v < 0]
    gross_wins, gross_losses = sum(wins), sum(losses)
    realized = gross_wins + gross_losses
    equity_change = model["ending"] - model["starting"]
    return {"winning_trades": len(wins), "losing_trades": len(losses),
            "flat_trades": len(values)-len(wins)-len(losses),
            "gross_wins": gross_wins, "gross_losses": gross_losses,
            "realized_pnl": realized, "equity_change_at_cost": equity_change,
            "unrealized_at_cost_difference": equity_change-realized,
            "profit_factor": gross_wins / -gross_losses if gross_losses else None,
            "hedge_economics": hedge_economics(model["trade_details"]),
            "note": "Open positions are carried at cost. Trade records may include legacy fills."}

"""Shrink realized per-asset returns toward zero for bounded position sizing."""


def allocation_scale(stats, coin, strength, gain, minimum, maximum):
    count, total_return = stats.get(coin, (0, 0.0))
    posterior = total_return/(strength+count)
    return max(minimum, min(maximum, 1+gain*posterior))


def record_return(stats, coin, pnl, invested):
    if invested <= 0:
        return
    count, total = stats.get(coin, (0, 0.0))
    # Bound each observation so one exceptional payout cannot dominate sizing.
    stats[coin] = [count+1, total+max(-1, min(1, pnl/invested))]

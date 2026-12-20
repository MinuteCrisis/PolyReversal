"""Research labels for quote reversals, separate from simulated fills."""
from .models import fee, max_buy_price, opposite


def quote_reversal(history, index, side, config):
    """Whether the opposite ask reaches the fee-adjusted target in the wait window."""
    current = history[index]
    entry = current.book(side).asks[0].price
    limit = max_buy_price(config.pair_target-entry-fee(1, entry, current.fee_rate),
                          current.fee_rate)
    due = current.ts+config.latency
    end = min(current.end, due+config.max_wait)
    for future in history[index+1:]:
        if future.ts > end:
            break
        if future.ts <= due:
            continue
        asks = future.book(opposite(side)).asks
        if asks and asks[0].price <= limit+1e-9:
            return True, future.ts-due
    return False, None

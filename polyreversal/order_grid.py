"""Conservative decimal rounding for hypothetical limit orders."""
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR


def decimal(value):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Invalid decimal value") from exc
    if not result.is_finite():
        raise ValueError("Nonfinite decimal value")
    return result


def limit_order(price, quantity, tick, minimum, side):
    """Return a grid-aligned order, or None when it is below the minimum."""
    price, quantity, tick, minimum = map(decimal, (price, quantity, tick, minimum))
    if (side not in ("BUY", "SELL") or not 0 < price < 1 or quantity <= 0
            or not 0 < tick < 1 or minimum <= 0):
        raise ValueError("Invalid order constraints")
    rounding = ROUND_FLOOR if side == "BUY" else ROUND_CEILING
    price = (price/tick).to_integral_value(rounding=rounding)*tick
    # Limit orders accept two decimal places of share size.
    quantity = (quantity*100).to_integral_value(rounding=ROUND_FLOOR)/100
    if not 0 < price < 1 or quantity < minimum:
        return None
    return price, quantity


def quote_limit(book, price, quantity, tick, minimum, side, fee_rate):
    """Quote a hypothetical limit order against displayed depth.

    Order size is rounded before matching. A partial fill may be smaller than
    the exchange's minimum submitted order size.
    """
    tick, rate = decimal(tick), decimal(fee_rate)
    if not 0 <= rate <= 1:
        raise ValueError("Invalid fee rate")
    order = limit_order(price, quantity, tick, minimum, side)
    if order is None:
        return None
    limit, requested = order
    remaining = requested
    fills = []
    levels = book.asks if side == "BUY" else book.bids
    parsed = [(decimal(level.price), decimal(level.size)) for level in levels]
    parsed.sort(key=lambda level: level[0], reverse=side == "SELL")
    for level_price, size in parsed:
        if not 0 < level_price < 1 or size <= 0 or level_price % tick:
            raise ValueError("Book level violates the supplied tick size")
        if (side == "BUY" and level_price > limit) or (side == "SELL" and level_price < limit):
            break
        take = min(size, remaining)
        fills.append((level_price, take))
        remaining -= take
        if remaining == 0:
            break
    notional = sum((p*q for p, q in fills), Decimal(0))
    fee = sum((q*rate*p*(1-p) for p, q in fills), Decimal(0))
    return {"limit": limit, "requested": requested, "filled": requested-remaining,
            "remaining": remaining, "notional": notional, "fee": fee, "fills": fills}

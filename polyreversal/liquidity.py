"""Conservative simulated consumption of displayed order-book depth."""
from .models import Book, Level


class LiquidityLedger:
    def __init__(self):
        self.used = {}

    def observe(self, market, side, book):
        for direction, levels in ((True, book.asks), (False, book.bids)):
            key = (market, side, direction)
            present = {level.price for level in levels}
            old = self.used.get(key, {})
            self.used[key] = {price: qty for price, qty in old.items() if price in present}

    def quote(self, market, side, book, quantity, limit, buy=True, depth_fraction=1):
        if not 0 < depth_fraction <= 1:
            raise ValueError("Depth fraction must be in (0, 1]")
        used = self.used.get((market, side, buy), {})
        levels = book.asks if buy else book.bids
        fills = []
        value = 0.0
        remaining = quantity
        for level in levels:
            if (buy and level.price > limit+1e-9) or (not buy and level.price < limit-1e-9):
                break
            take = min(remaining, max(0, level.size*depth_fraction-used.get(level.price, 0)))
            if take > 0:
                fills.append((level.price, take))
                value += take*level.price
                remaining -= take
            if remaining <= 1e-9:
                break
        return quantity-remaining, value, fills

    def commit(self, market, side, fills, buy=True):
        used = self.used.setdefault((market, side, buy), {})
        for price, qty in fills:
            used[price] = used.get(price, 0) + qty

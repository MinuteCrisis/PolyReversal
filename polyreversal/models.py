from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Level:
    price: float
    size: float

    def __post_init__(self):
        if not (isfinite(self.price) and 0 < self.price < 1 and isfinite(self.size) and self.size > 0):
            raise ValueError("Invalid book level")


@dataclass(frozen=True)
class Book:
    asks: tuple[Level, ...]
    bids: tuple[Level, ...] = ()

    @classmethod
    def parse(cls, data):
        def levels(key, reverse):
            return tuple(sorted((Level(float(x["price"]), float(x["size"])) for x in data.get(key, [])),
                                key=lambda x: x.price, reverse=reverse))
        return cls(levels("asks", False), levels("bids", True))

    def fill(self, quantity, limit, buy=True):
        """Return executable quantity and notional against this snapshot."""
        if quantity <= 0:
            return 0.0, 0.0
        filled = value = 0.0
        for level in self.asks if buy else self.bids:
            if (buy and level.price > limit + 1e-9) or (not buy and level.price < limit - 1e-9):
                break
            take = min(quantity - filled, level.size)
            filled += take
            value += take * level.price
            if filled >= quantity - 1e-9:
                break
        return filled, value


@dataclass(frozen=True)
class Snapshot:
    market: str
    coin: str
    ts: float
    start: float
    end: float
    up: Book
    down: Book
    fee_rate: float
    underlying: float | None = None
    opening: float | None = None
    reference_source: str | None = None
    volume: float | None = None
    min_up: float = 5
    min_down: float = 5

    @classmethod
    def parse(cls, row):
        s = cls(str(row["market"]), str(row["coin"]), float(row["ts"]), float(row["start"]),
                float(row["end"]), Book.parse(row["up"]), Book.parse(row["down"]),
                float(row["fee_rate"]), row.get("underlying"), row.get("opening"), row.get("reference_source"),
                row.get("volume"), float(row.get("min_up", 5)), float(row.get("min_down", 5)))
        if not all(isfinite(x) for x in (s.ts, s.start, s.end, s.fee_rate)) or not s.start <= s.ts < s.end or not 0 <= s.fee_rate <= 1:
            raise ValueError("Invalid snapshot times or fee rate")
        if any(x is not None and (not isfinite(x) or x <= 0) for x in (s.underlying, s.opening)):
            raise ValueError("Invalid reference price")
        if s.volume is not None and (not isfinite(s.volume) or s.volume < 0):
            raise ValueError("Invalid interval volume")
        if not all(isfinite(x) and x > 0 for x in (s.min_up, s.min_down)):
            raise ValueError("Invalid minimum order size")
        return s

    def book(self, side):
        return self.up if side == "UP" else self.down

    def minimum(self, side):
        return self.min_up if side == "UP" else self.min_down


def fee(quantity, notional, rate):
    # Apply the documented taker formula to the average execution price.
    if quantity <= 0:
        return 0.0
    price = notional / quantity
    return quantity * rate * price * (1 - price)


def fill_fee(fills, rate):
    """Charge each simulated match at its own execution price."""
    return sum(fee(quantity, quantity*price, rate) for price, quantity in fills)


def max_buy_price(all_in, rate):
    """Highest price whose taker fee fits the per-share budget."""
    if all_in <= 0:
        return 0.0
    lo, hi = 0.0, min(1.0, all_in)
    for _ in range(40):
        mid = (lo+hi)/2
        if mid + rate*mid*(1-mid) <= all_in:
            lo = mid
        else:
            hi = mid
    return lo


def opposite(side):
    return "DOWN" if side == "UP" else "UP"

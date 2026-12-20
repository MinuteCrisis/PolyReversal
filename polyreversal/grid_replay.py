"""Research replay with explicit order-grid constraints."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from .fixed_portfolio_eval import evaluate
from .indexed_portfolio_eval import index_snapshots
from .liquidity import LiquidityLedger
from .order_grid import decimal, limit_order
from .prearmed_hedge_simulator import PrearmedHedgeSimulator


class GridLedger(LiquidityLedger):
    def __init__(self, constraints):
        super().__init__()
        self.constraints = constraints

    def quote(self, market, side, book, quantity, limit, buy=True, depth_fraction=1):
        tick, minimum = self.constraints.get(id(book), (None, None))
        if tick is None or minimum is None or quantity <= 0:
            return 0, 0, []
        tick = decimal(tick)
        if not 0 < tick < 1:
            return 0, 0, []
        limit = decimal(limit)
        if (buy and limit < tick) or (not buy and limit > 1-tick):
            return 0, 0, []
        # An unrestricted sell floor of zero is equivalent to the lowest tick.
        price = max(tick, min(1-tick, limit))
        order = limit_order(price, quantity, tick, minimum, "BUY" if buy else "SELL")
        if order is None:
            return 0, 0, []
        price, quantity = order
        levels = book.asks if buy else book.bids
        if any(decimal(level.price) % tick for level in levels):
            return 0, 0, []
        return super().quote(market, side, book, float(quantity), float(price), buy, depth_fraction)


def factory(metadata, assumed_tick=None):
    class GridReplay(PrearmedHedgeSimulator):
        def run(self, snapshots, *args, **kwargs):
            snapshots = list(snapshots)
            constraints = {}
            for s in snapshots:
                ticks = metadata.get((s.market, s.ts), (None, None))
                constraints[id(s.up)] = (ticks[0] or assumed_tick, s.min_up)
                constraints[id(s.down)] = (ticks[1] or assumed_tick, s.min_down)
            # This isolated research command runs serially in its own process.
            with patch("polyreversal.prearmed_hedge_simulator.LiquidityLedger",
                       lambda: GridLedger(constraints)):
                return super().run(snapshots, *args, **kwargs)
    return GridReplay


def run(path, assumed_tick=None):
    if assumed_tick is not None and not 0 < decimal(assumed_tick) < 1:
        raise ValueError("Assumed tick must be between zero and one")
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        index_snapshots(db)
        now = time.time()
        metadata = {(market, ts): (up, down) for market, ts, up, down in db.execute(
            """SELECT market,ts,json_extract(payload,'$.tick_up'),
               json_extract(payload,'$.tick_down') FROM snapshots WHERE ts<=?""", (now,))}
        results = {}
        for name, simulator in (("original", PrearmedHedgeSimulator),
                                ("grid", factory(metadata, assumed_tick))):
            results[name] = evaluate(db, now, ["study"], ["base"], simulator_factory=simulator,
                preset_options={"study": {"controller": "drawdown"}}, fee_scenario="current_category")
    return {"policies": results, "assumed_tick": assumed_tick,
            "warning": "Missing ticks block grid orders unless an explicit assumption is supplied. "
            "Results use displayed depth and assumed fees. Queue priority remains unknown."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--assumed-tick")
    a = p.parse_args()
    result = run(a.db, a.assumed_tick)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"output": a.output}))


if __name__ == "__main__":
    main()

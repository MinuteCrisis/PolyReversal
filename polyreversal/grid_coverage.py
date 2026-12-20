"""Audit recorded tick metadata and hypothetical minimum-size quotes."""
import argparse
import json
import sqlite3
import time
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from .grid_replay import GridLedger
from .models import Snapshot
from .order_grid import decimal


def inspect(path, since, until):
    if until < since:
        raise ValueError("Invalid time range")
    totals = Counter()
    coins = defaultdict(Counter)
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        for (raw,) in db.execute("SELECT payload FROM snapshots WHERE ts>=? AND ts<=? ORDER BY ts",
                                  (since, until)):
            row = json.loads(raw)
            snapshot = Snapshot.parse(row)
            for side in ("UP", "DOWN"):
                book = snapshot.book(side)
                tick = row.get("tick_"+side.lower())
                flags = ["sides"]
                if tick is None:
                    flags.append("missing_tick")
                else:
                    try:
                        tick = decimal(tick)
                        valid = 0 < tick < 1 and all(
                            decimal(level.price) % tick == 0 for level in book.asks+book.bids)
                    except ValueError:
                        valid = False
                    if not valid:
                        flags.append("invalid_grid")
                    else:
                        flags.append("valid_grid")
                        if book.asks:
                            ledger = GridLedger({id(book): (tick, snapshot.minimum(side))})
                            q, _, _ = ledger.quote(snapshot.market, side, book,
                                                    snapshot.minimum(side), book.asks[0].price)
                            flags.append("quotable" if q > 0 else "insufficient_depth")
                        else:
                            flags.append("no_ask")
                totals.update(flags)
                coins[snapshot.coin].update(flags)
    return {"since": since, "until": until, "totals": totals, "by_coin": dict(coins),
            "warning": "Displayed depth is hypothetical and does not establish a fill."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/predictor-live.sqlite")
    parser.add_argument("--minutes", type=float, default=60)
    args = parser.parse_args()
    if args.minutes <= 0:
        parser.error("Minutes must be positive")
    now = time.time()
    print(json.dumps(inspect(args.db, now-args.minutes*60, now), indent=2))


if __name__ == "__main__":
    main()

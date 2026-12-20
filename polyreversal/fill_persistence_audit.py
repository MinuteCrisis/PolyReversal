"""Measure quote persistence after simulated hedge fills."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .models import Snapshot


def retained(fill, snapshot):
    book = snapshot.book(fill["side"])
    levels = book.asks if fill.get("action", "buy") == "buy" else book.bids
    available = {l.price: l.size for l in levels}
    needed = {}
    for price, qty in fill["levels"]:
        needed[price] = needed.get(price, 0)+qty
    return all(available.get(price, 0)+1e-6 >= qty for price,qty in needed.items())


def run(source, state, delay=2, max_gap=15):
    if delay <= 0 or max_gap <= 0:
        raise ValueError("Delay and maximum gap must be positive")
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(Path(state).resolve().as_uri()+"?mode=ro", uri=True)) as shadow:
        src.execute("BEGIN")
        data = json.loads(shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()[0])
        models = {}
        for name, cp in data["checkpoints"].items():
            counts = dict(retained=0, moved=0, missing=0)
            for trade in cp["trades"]:
                for fill in trade.get("fills", []):
                    if fill.get("leg") != "hedge":
                        continue
                    row = src.execute("""SELECT ts,payload FROM snapshots WHERE market=? AND ts>=?
                        ORDER BY ts LIMIT 1""", (trade["market"], fill["ts"]+delay)).fetchone()
                    if row is None or row[0]-fill["ts"]-delay > max_gap or row[0] > data["watermark"]:
                        counts["missing"] += 1
                    elif retained(fill, Snapshot.parse(json.loads(row[1]))):
                        counts["retained"] += 1
                    else:
                        counts["moved"] += 1
            models[name] = counts
    return {"watermark": data["watermark"], "delay": delay, "models": models,
            "warning": "Quote persistence is a sensitivity diagnostic. A moved quote can still "
                       "have filled earlier; a retained quote does not prove execution."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--delay", type=float, default=2)
    a = p.parse_args()
    print(json.dumps(run(a.db, a.state, a.delay), indent=2))


if __name__ == "__main__":
    main()

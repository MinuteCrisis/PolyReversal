"""Detect duplicated displayed liquidity across paper fills at one timestamp."""
import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .models import Snapshot


def aggregate(trades):
    used = defaultdict(float)
    for trade in trades:
        for fill in trade.get("fills", []):
            for price, quantity in fill.get("levels", []):
                key = (trade["market"], fill["ts"], fill["side"],
                       fill.get("action", "buy"), price)
                used[key] += quantity
    return used


def run(source, state):
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(Path(state).resolve().as_uri()+"?mode=ro", uri=True)) as shadow:
        src.execute("BEGIN")
        data = json.loads(shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()[0])
        models = {}
        for name, checkpoint in data["checkpoints"].items():
            errors = []
            for (market, ts, side, action, price), used in aggregate(checkpoint["trades"]).items():
                row = src.execute("SELECT payload FROM snapshots WHERE market=? AND ts=?",
                                  (market, ts)).fetchone()
                if row is None:
                    errors.append({"market": market, "ts": ts, "reason": "missing_snapshot"})
                    continue
                snap = Snapshot.parse(json.loads(row[0]))
                book = snap.book(side)
                levels = book.asks if action == "buy" else book.bids
                available = sum(level.size for level in levels if level.price == price)
                if used > available+1e-6:
                    errors.append({"market": market, "ts": ts, "side": side, "action": action,
                                   "price": price, "used": used, "available": available})
            models[name] = {"errors": errors}
        return {"watermark": data["watermark"], "models": models,
                "scope": "Closed trades at identical timestamps only. Persistent consumption, "
                         "open positions and queue priority require separate checks."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    a = p.parse_args()
    print(json.dumps(run(a.db, a.state), indent=2))


if __name__ == "__main__":
    main()

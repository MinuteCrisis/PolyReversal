"""Check paper fills against the recorded books at their execution timestamps."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .models import Snapshot, fill_fee


def check_fill(fill, snapshot, tolerance=1e-6):
    errors = []
    side = fill["side"]
    if side not in ("UP", "DOWN"):
        return ["invalid_side"]
    action = fill.get("action", "buy")
    if action not in ("buy", "sell"):
        return ["invalid_action"]
    book = snapshot.book(side)
    available = {level.price: level.size for level in (book.asks if action == "buy" else book.bids)}
    used = {}
    levels = fill.get("levels", [])
    for price, qty in levels:
        used[price] = used.get(price, 0) + qty
        if qty <= 0:
            errors.append("nonpositive_quantity")
    for price, qty in used.items():
        if qty > available.get(price, 0)+tolerance:
            errors.append("unavailable_depth")
    quantity = sum(q for _,q in levels)
    notional = sum(p*q for p,q in levels)
    for label, actual, expected in (
        ("quantity", fill["quantity"], quantity),
        ("notional", fill["notional"], notional),
        ("fee", fill["fee"], fill_fee(levels, snapshot.fee_rate)),
    ):
        if abs(actual-expected) > tolerance:
            errors.append(label)
    return errors


def run(source, state):
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(Path(state).resolve().as_uri()+"?mode=ro", uri=True)) as shadow:
        src.execute("BEGIN")
        row = shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if not row:
            return {"status": "not_started"}
        data = json.loads(row[0])
        results = {}
        for name, checkpoint in data["checkpoints"].items():
            checked = missing = legacy = 0
            errors = []
            for trade in checkpoint["trades"]:
                fills = trade.get("fills")
                if not fills:
                    legacy += 1
                    continue
                for fill in fills:
                    book = src.execute("SELECT payload FROM snapshots WHERE market=? AND ts=?",
                                       (trade["market"], fill["ts"])).fetchone()
                    if book is None:
                        missing += 1
                        continue
                    checked += 1
                    problems = check_fill(fill, Snapshot.parse(json.loads(book[0])))
                    if problems:
                        errors.append({"market": trade["market"], "ts": fill["ts"],
                                       "errors": problems})
            results[name] = {"checked_fills": checked, "missing_snapshots": missing,
                             "legacy_trades": legacy, "errors": errors}
    return {"status": "evaluated", "watermark": data["watermark"], "models": results,
            "warning": "Checks individual displayed fills. Shared depth, queue priority "
                       "and actual execution are not verified."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    a = p.parse_args()
    print(json.dumps(run(a.db, a.state), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

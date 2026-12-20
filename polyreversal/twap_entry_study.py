"""Exploratory first-signal return gating using a TWAP proxy forecast."""
import argparse
import json
import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .opportunity_audit import first_signal
from .reference_audit import twap
from .simulator import Config
from .target_selection import label
from .twap_forecast import forecast


def compare(rows, prior=10):
    if prior < 1:
        raise ValueError("Prior must be positive")
    rows = sorted(rows, key=lambda r: (r["ts"], r["market"]))
    if any(r["available"] <= r["ts"] for r in rows):
        raise ValueError("Labels must follow signals")
    if any(not math.isfinite(r["probability"]) or not 0 <= r["probability"] <= 1 for r in rows):
        raise ValueError("Probabilities must be finite and in [0, 1]")
    pending = sorted(rows, key=lambda r: r["available"])
    stats = defaultdict(lambda: [0, 0.0])
    cursor = selected = eligible = filled = selected_filled = 0
    total = policy = 0.0
    for row in rows:
        while cursor < len(pending) and pending[cursor]["available"] <= row["ts"]:
            past = pending[cursor]
            key = min(4, int(past["probability"]*5))
            stats[key][0] += 1
            stats[key][1] += past["pnl"]
            cursor += 1
        if cursor < prior:
            continue
        key = min(4, int(row["probability"]*5))
        n, pnl = stats[key]
        estimate = (pnl+prior*total_from_stats(stats)/cursor)/(n+prior)
        eligible += 1
        total += row["pnl"]
        filled += int(row.get("filled", False))
        if estimate > 0:
            selected += 1
            selected_filled += int(row.get("filled", False))
            policy += row["pnl"]
    return {"signals": len(rows), "warmup": len(rows)-eligible, "eligible": eligible,
            "selected": selected, "filled": filled, "selected_filled": selected_filled,
            "unfilled": eligible-filled, "policy_pnl": policy, "take_all_pnl": total,
            "warning": "Isolated simulated signals, not a portfolio balance. Missing reference and incomplete paths excluded."}


def total_from_stats(stats):
    return sum(v[1] for v in stats.values())


def run(path):
    uri = Path(path).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        series = {}
        for coin, ts, price in db.execute("SELECT coin,ts,price FROM reference_prices WHERE source='binance_spot' ORDER BY coin,ts"):
            times, prices = series.setdefault(coin, ([], []))
            times.append(ts)
            prices.append(price)
        rows = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IN ('UP','DOWN') AND m.resolved_at IS NOT NULL
            ORDER BY s.market,s.ts""")
        records = []
        config = Config()
        for _, group in groupby(rows, lambda r: r[0]):
            group = list(group)
            history = [Snapshot.parse(json.loads(r[1])) for r in group]
            i = first_signal(history, config)
            if i is None or history[i].coin not in series:
                continue
            s = history[i]
            times, prices = series[s.coin]
            opening = twap(times, prices, s.start)
            if opening is None:
                continue
            p = forecast(times, prices, s.ts, s.end, opening)
            if p is None:
                continue
            record = label(history, group[0][2], group[0][3], config)
            if record is None:
                continue
            _, side = min((s.book(k).asks[0].price, k) for k in ("UP", "DOWN")
                          if s.book(k).asks and s.book(k).asks[0].price <= config.entry)
            records.append({"market": s.market, "ts": s.ts, "available": record["available"],
                            "probability": p if side == "UP" else 1-p, "pnl": record["pnl"][.90],
                            "filled": record["filled"]})
    return {**compare(records), "warning_detail": "Binance spot proxy and reconstructed opening; receipt times unverified. "
            "First signal, fixed .90 pair target, full-fill simulation. Reused history is exploratory."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

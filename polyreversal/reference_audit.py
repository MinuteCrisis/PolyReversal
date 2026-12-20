"""Audit Binance spot and reconstructed TWAP as settlement proxies."""
import argparse
import json
import sqlite3
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path


def spot(times, prices, at, max_age=5):
    i = bisect_right(times, at)-1
    return prices[i] if i >= 0 and at-times[i] <= max_age else None


def twap(times, prices, at, window=60, max_age=5):
    """Integrate a causal step-price series over the full trailing window."""
    if window <= 0 or max_age <= 0:
        raise ValueError("Positive window and maximum age required")
    start = at-window
    i = bisect_right(times, start)-1
    if i < 0 or start-times[i] > max_age:
        return None
    cursor, total = start, 0.0
    while cursor < at:
        next_time = min(at, times[i+1]) if i+1 < len(times) else at
        if next_time-times[i] > max_age:
            return None
        total += (next_time-cursor)*prices[i]
        cursor = next_time
        i += 1
    return total/window


def direction(current, opening):
    return "UP" if current >= opening else "DOWN"


def counters():
    return {"paired": 0, "spot_correct": 0, "twap_correct": 0, "missing": 0,
            "spot_available": 0, "spot_correct_all": 0,
            "twap_available": 0, "twap_correct_all": 0}


def evaluate(db, source="binance_spot", horizons=(300, 120, 60, 30, 0)):
    series = {}
    for coin, ts, price in db.execute(
            "SELECT coin,ts,price FROM reference_prices WHERE source=? ORDER BY coin,ts",
            (source,)):
        times, prices = series.setdefault(coin, ([], []))
        times.append(ts)
        prices.append(price)
    results = {}
    markets = db.execute("""SELECT id,json_extract(payload,'$.coin'),
        json_extract(payload,'$.start'),json_extract(payload,'$.end'),outcome
        FROM markets WHERE outcome IN ('UP','DOWN')""")
    for market, coin, start, end, outcome in markets:
        if coin not in series or start is None or end is None:
            continue
        times, prices = series[coin]
        opening_spot = spot(times, prices, start)
        opening_twap = twap(times, prices, start)
        for horizon in horizons:
            at = end-horizon
            if at < start:
                continue
            current_spot = spot(times, prices, at)
            current_twap = twap(times, prices, at)
            key = str(horizon)
            group = results.setdefault(key, {**counters(), "by_coin": {}})
            local = group["by_coin"].setdefault(coin, counters())
            for g in (group, local):
                if opening_spot is not None and current_spot is not None:
                    g["spot_available"] += 1
                    g["spot_correct_all"] += direction(current_spot, opening_spot) == outcome
                if opening_twap is not None and current_twap is not None:
                    g["twap_available"] += 1
                    g["twap_correct_all"] += direction(current_twap, opening_twap) == outcome
            if any(v is None for v in (opening_spot, opening_twap, current_spot, current_twap)):
                group["missing"] += 1
                local["missing"] += 1
                continue
            for g in (group, local):
                g["paired"] += 1
                g["spot_correct"] += direction(current_spot, opening_spot) == outcome
                g["twap_correct"] += direction(current_twap, opening_twap) == outcome
    for group in results.values():
        for g in [group, *group["by_coin"].values()]:
            n = g["paired"]
            g["spot_accuracy"] = g["spot_correct"]/n if n else None
            g["twap_accuracy"] = g["twap_correct"]/n if n else None
            for kind in ("spot", "twap"):
                available = g[kind+"_available"]
                g[kind+"_accuracy_all"] = g[kind+"_correct_all"]/available if available else None
    return {"source": source, "horizon_seconds": results,
            "warning": "Binance TWAP is a proxy for Chainlink TWAP. At nonzero horizons "
                       "these are directional forecasts. At zero they are settlement proxies. "
                       "Exchange timestamps do not establish local receipt time."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--source", default="binance_spot")
    args = parser.parse_args()
    with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        result = evaluate(db, args.source)
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: {x:y for x,y in v.items() if x != "by_coin"}
                      for k,v in result["horizon_seconds"].items()}, indent=2))


if __name__ == "__main__":
    main()

"""Causal log-price diffusion approximation for a trailing TWAP at expiry."""
import argparse
import json
import math
import sqlite3
from bisect import bisect_right
from contextlib import closing
from pathlib import Path

from .reference_audit import spot, twap


def forecast(times, prices, at, end, opening, window=60, lookback=300, max_age=5):
    """Approximate probability final geometric TWAP exceeds opening.

    Uses only prices timestamped at or before at. Brownian log-price dynamics
    and constant future drift are approximations. Return None for missing data.
    """
    if window <= 0 or lookback < 10 or max_age <= 0 or end <= at or opening <= 0:
        raise ValueError("Invalid forecast settings")
    current = spot(times, prices, at, max_age)
    if current is None or current <= 0:
        return None
    step = min(5, max_age)
    samples = [spot(times, prices, at-i*step, max_age)
               for i in range(int(lookback//step), -1, -1)]
    if any(p is None or p <= 0 for p in samples):
        return None
    variance_rate = sum(math.log(b/a)**2 for a, b in zip(samples, samples[1:]))/(step*(len(samples)-1))
    remaining = end-at
    future = min(window, remaining)
    known = window-future
    mean = math.log(current)*future/window
    if known > 0:
        # Integrate historical log prices over the already observed portion.
        left = max(0, bisect_right(times, at-known)-1)
        right = bisect_right(times, at)
        logs = [math.log(p) for p in prices[left:right]]
        past = twap(times[left:right], logs, at, known, max_age)
        if past is None:
            return None
        mean += past*known/window
    variance = variance_rate*(max(0, remaining-window)*future**2+future**3/3)/window**2
    if variance <= 0:
        return float(mean >= math.log(opening))
    z = (mean-math.log(opening))/math.sqrt(variance)
    return .5*(1+math.erf(z/math.sqrt(2)))


def evaluate(db, source="binance_spot", horizons=(300, 120, 60, 30)):
    series = {}
    for coin, ts, price in db.execute("SELECT coin,ts,price FROM reference_prices WHERE source=? ORDER BY coin,ts", (source,)):
        times, prices = series.setdefault(coin, ([], []))
        times.append(ts)
        prices.append(price)
    stats = {h: {"markets": 0, "paired": 0, "forecast_brier_sum": 0.0, "diffusion_spot_brier_sum": 0.0,
                 "spot_brier_sum": 0.0, "twap_brier_sum": 0.0} for h in horizons}
    for coin, start, end, outcome in db.execute("""SELECT json_extract(payload,'$.coin'),
            json_extract(payload,'$.start'),json_extract(payload,'$.end'),outcome
            FROM markets WHERE outcome IN ('UP','DOWN')"""):
        if coin not in series or start is None or end is None:
            continue
        times, prices = series[coin]
        opening = twap(times, prices, start)
        for horizon, group in stats.items():
            at = end-horizon
            if at < start or horizon <= 0:
                continue
            group["markets"] += 1
            if opening is None:
                continue
            current = spot(times, prices, at)
            trailing = twap(times, prices, at)
            p = forecast(times, prices, at, end, opening)
            spot_p = forecast(times, prices, at, end, opening, window=1)
            if any(v is None for v in (current, trailing, p, spot_p)):
                continue
            y = float(outcome == "UP")
            group["paired"] += 1
            group["forecast_brier_sum"] += (p-y)**2
            group["diffusion_spot_brier_sum"] += (spot_p-y)**2
            group["spot_brier_sum"] += (float(current >= opening)-y)**2
            group["twap_brier_sum"] += (float(trailing >= opening)-y)**2
    for group in stats.values():
        for name in ("forecast", "diffusion_spot", "spot", "twap"):
            total = group.pop(name+"_brier_sum")
            group[name+"_brier"] = total/group["paired"] if group["paired"] else None
    return {"source": source, "horizons": stats, "warning": "Proxy log-TWAP diffusion, reconstructed opening. "
            "Binance timestamps lack receipt-time guarantees and differ from Chainlink. Lower Brier is better. "
            "No trading policy or P&L is validated."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--source", default="binance_spot")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        result = evaluate(db, a.source)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

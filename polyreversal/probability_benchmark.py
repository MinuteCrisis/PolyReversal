"""Paired, causal probability scoring against recorded UP midquotes."""
import argparse
import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

from .twap_forecast import forecast
from .reference_audit import twap


def scores(pairs):
    """Score binary outcomes. Calibration bins use equal probability widths."""
    bins = [{"count": 0, "probability_sum": 0., "outcome_sum": 0.} for _ in range(10)]
    brier = loss = 0.
    for p, y in pairs:
        if not 0 <= p <= 1 or y not in (0, 1):
            raise ValueError("Invalid probability or outcome")
        q = min(1-1e-12, max(1e-12, p))
        brier += (p-y)**2
        loss -= y*math.log(q)+(1-y)*math.log1p(-q)
        b = bins[min(9, int(p*10))]
        b["count"] += 1
        b["probability_sum"] += p
        b["outcome_sum"] += y
    n = len(pairs)
    for b in bins:
        count = b["count"]
        b["mean_probability"] = b.pop("probability_sum")/count if count else None
        b["observed_frequency"] = b.pop("outcome_sum")/count if count else None
        # Remove the accumulators for empty bins as well.
        b.pop("probability_sum", None)
        b.pop("outcome_sum", None)
    return {"count": n, "brier": brier/n if n else None,
            "log_loss": loss/n if n else None, "calibration_bins": bins}


def evaluate(db, cutoff, source="binance_spot", horizon=300):
    if horizon <= 0:
        raise ValueError("Positive horizon required")
    series = {}
    for coin, ts, price in db.execute(
            "SELECT coin,ts,price FROM reference_prices WHERE source=? AND ts<=? ORDER BY coin,ts",
            (source, cutoff)):
        t, p = series.setdefault(coin, ([], []))
        t.append(ts)
        p.append(price)
    pairs = []
    skipped = {"missing_reference": 0, "missing_quote": 0, "invalid_quote": 0, "outside_window": 0}
    for market, coin, start, end, outcome in db.execute("""SELECT id,json_extract(payload,'$.coin'),
            json_extract(payload,'$.start'),json_extract(payload,'$.end'),outcome FROM markets
            WHERE outcome IN ('UP','DOWN') AND resolved_at<=? ORDER BY resolved_at,id""", (cutoff,)):
        if start is None or end is None or end-horizon < start or end > cutoff:
            skipped["outside_window"] += 1
            continue
        at = end-horizon
        if coin not in series:
            skipped["missing_reference"] += 1
            continue
        times, prices = series[coin]
        opening = twap(times, prices, start)
        p = forecast(times, prices, at, end, opening) if opening else None
        if p is None:
            skipped["missing_reference"] += 1
            continue
        row = db.execute("""SELECT payload FROM snapshots WHERE market=? AND ts<=? AND ts>=?
                            ORDER BY ts DESC LIMIT 1""", (market, at, max(start, at-10))).fetchone()
        if not row:
            skipped["missing_quote"] += 1
            continue
        up = json.loads(row[0]).get("up", {})
        bids = [float(x["price"]) for x in up.get("bids", []) if x["size"] > 0]
        asks = [float(x["price"]) for x in up.get("asks", []) if x["size"] > 0]
        if not bids or not asks or not 0 < max(bids) <= min(asks) < 1:
            skipped["invalid_quote"] += 1
            continue
        midpoint = (max(bids)+min(asks))/2
        pairs.append({"market": market, "coin": coin, "decision_ts": at, "forecast": p,
                      "market_mid": midpoint, "outcome": int(outcome == "UP")})
    return {"evidence": "EXPLORATORY", "cutoff": cutoff, "source": source, "horizon_seconds": horizon,
            "skipped": skipped, "forecast": scores([(r["forecast"], r["outcome"]) for r in pairs]),
            "market_mid": scores([(r["market_mid"], r["outcome"]) for r in pairs]),
            "records": pairs, "warning": "Proxy reference and exchange timestamps lack receipt-time guarantees. "
            "Midquotes are not executable prices. No net trading performance is implied."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", required=True)
    p.add_argument("--cutoff", type=float, required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        result = evaluate(db, a.cutoff)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k: {s: result[k][s] for s in ("count", "brier", "log_loss")}
                      for k in ("forecast", "market_mid")}, indent=2))


if __name__ == "__main__":
    main()

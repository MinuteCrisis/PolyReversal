"""Compare paper fees with documented precision under two match groupings."""
import argparse
import json
import sqlite3
from contextlib import closing
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

UNIT = Decimal("0.00001")


def rounded_fee(levels, rate):
    """Estimate rounding per level and per fill, with explicit half-up rounding."""
    rate = Decimal(str(rate))
    if not rate.is_finite() or not 0 <= rate <= 1:
        raise ValueError("Invalid fee rate")
    fees = []
    for price, quantity in levels:
        p, q = Decimal(str(price)), Decimal(str(quantity))
        if not (p.is_finite() and q.is_finite() and 0 <= p <= 1 and q >= 0):
            raise ValueError("Invalid fill level")
        fees.append(q * rate * p * (1-p))
    quantize = lambda x: x.quantize(UNIT, rounding=ROUND_HALF_UP)
    return sum(map(quantize, fees), Decimal(0)), quantize(sum(fees, Decimal(0)))


def run(source, state):
    uri = lambda p: Path(p).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri(source), uri=True)) as src, \
            closing(sqlite3.connect(uri(state), uri=True)) as shadow:
        src.execute("BEGIN")
        row = shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if not row:
            return {"status": "not_started"}
        data = json.loads(row[0])
        models = {}
        for name, cp in data["checkpoints"].items():
            checked = missing = legacy = 0
            recorded = level_rounded = fill_rounded = Decimal(0)
            rows = []
            for trade in cp["trades"]:
                if not trade.get("fills"):
                    legacy += 1
                    continue
                for fill in trade["fills"]:
                    book = src.execute("SELECT payload FROM snapshots WHERE market=? AND ts=?",
                                       (trade["market"], fill["ts"])).fetchone()
                    if not book:
                        missing += 1
                        continue
                    rate = json.loads(book[0]).get("fee_rate")
                    if rate is None or "levels" not in fill or "fee" not in fill:
                        missing += 1
                        continue
                    by_level, by_fill = rounded_fee(fill["levels"], rate)
                    charged = Decimal(str(fill["fee"]))
                    checked += 1
                    recorded += charged
                    level_rounded += by_level
                    fill_rounded += by_fill
                    rows.append({"market": trade["market"], "ts": fill["ts"],
                                 "recorded": float(charged), "per_level": float(by_level),
                                 "per_fill": float(by_fill)})
            models[name] = {"checked_fills": checked, "missing": missing, "legacy_trades": legacy,
                            "recorded_fees": float(recorded), "per_level_fees": float(level_rounded),
                            "per_fill_fees": float(fill_rounded),
                            "pnl_adjustment_per_level": float(recorded-level_rounded),
                            "pnl_adjustment_per_fill": float(recorded-fill_rounded), "fills": rows}
    return {"status": "evaluated", "watermark": data["watermark"], "models": models,
            "warning": "Half-up rounding and match grouping are assumptions. Adjustments cover checked "
                       "closed-trade fills only and do not recompute portfolio sizing."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    a = p.parse_args()
    print(json.dumps(run(a.db, a.state), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

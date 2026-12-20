"""Read-only technical indicators for the latest recorded market references."""
import argparse
import json
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .models import Snapshot
from .technical_indicators import calculate, observed_bars


def summarize(rows, now, seconds=10, period=14):
    by_coin = defaultdict(list)
    for s in rows:
        if s.ts <= now < s.end and s.underlying is not None:
            by_coin[s.coin].append(s)
    result = {}
    for coin, history in sorted(by_coin.items()):
        history.sort(key=lambda s: s.ts)
        latest = history[-1]
        history = [s for s in history if s.market == latest.market
                   and s.reference_source == latest.reference_source]
        bars = observed_bars([(s.ts, s.underlying) for s in history], seconds)
        result[coin] = {"market": latest.market, "source": latest.reference_source,
                        "age_seconds": now-latest.ts, "stale": now-latest.ts > 15,
                        "observations": len(history), "bars": len(bars),
                        "indicators": calculate(bars, latest.opening, period)}
    return result


def run(path, seconds=10, period=14, now=None):
    now = time.time() if now is None else now
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts>=? AND ts<=? ORDER BY ts",
            (now-900, now))]
    return {"as_of": now, "bar_seconds": seconds, "period": period,
            "assets": summarize(rows, now, seconds, period),
            "warning": "Bars use observed reference samples, including the current partial bar. "
                       "VWAP is unavailable without traded reference volume. Reference feeds "
                       "may be proxies for settlement."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--bar-seconds", type=int, default=10)
    p.add_argument("--period", type=int, default=14)
    a = p.parse_args()
    print(json.dumps(run(a.db, a.bar_seconds, a.period), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

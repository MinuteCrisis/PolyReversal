"""Supplement the frozen coverage gate with two-sided book quality evidence."""
import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .forward_gate import DAY
from .collector import COINS
from .models import Snapshot


def usable(payload, market, ts, coin=None):
    try:
        s = Snapshot.parse(json.loads(payload))
        if s.market != market or s.ts != ts or (coin is not None and s.coin != coin):
            return False
        return all(b.asks and b.bids and b.bids[0].price < b.asks[0].price
                   for b in (s.up, s.down))
    except (ValueError, TypeError, KeyError):
        return False


def measure(db, start, end, hold=6, coins=COINS):
    if start % DAY or end % DAY or end <= start or hold <= 0:
        raise ValueError("Expected complete UTC days and positive hold")
    seconds = defaultdict(float)
    last_end = defaultdict(lambda: start)
    rejected = 0
    rows = db.execute("""SELECT s.ts,s.market,s.payload,json_extract(m.payload,'$.coin'),
        json_extract(m.payload,'$.end') FROM snapshots s JOIN markets m ON m.id=s.market
        WHERE s.ts>=? AND s.ts<? ORDER BY s.ts,s.market""", (start, end))
    for ts, market, payload, coin, expiry in rows:
        if coin not in coins or expiry is None:
            continue
        if not usable(payload, market, ts, coin):
            rejected += 1
            continue
        a, b = max(ts, last_end[coin], start), min(ts+hold, expiry, end)
        if b <= a:
            continue
        last_end[coin] = b
        while a < b:
            day = int(a//DAY)
            until = min(b, (day+1)*DAY)
            seconds[(day, coin)] += until-a
            a = until
    fractions = {str(d): {c: seconds[(d,c)]/DAY for c in coins}
                 for d in range(int(start//DAY), int(end//DAY))}
    low = [d for d, v in fractions.items()
           if min(v.values()) < .80 or sum(v.values())/len(coins) < .90]
    return {"coverage": fractions, "low_coverage_days": low, "rejected_snapshots": rejected,
            "warning": "Supplemental evidence only. Nonempty uncrossed books do not prove "
                       "executable fills or correct reference prices."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--manifest", required=True)
    a = p.parse_args()
    manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        print(json.dumps(measure(db, manifest["start"], manifest["end"]), indent=2))


if __name__ == "__main__":
    main()

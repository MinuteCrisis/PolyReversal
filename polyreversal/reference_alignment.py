"""Check recorded reference sources against current contract descriptions."""
import argparse
import json
import sqlite3
import time
from pathlib import Path

from .collector import COINS


def classify(coin, rules, source):
    text = (rules or "").lower()
    url = f"data.chain.link/streams/{coin.lower()}-usd-twap-60s-streams"
    if url not in text or "chainlink" not in text or "60-second" not in text:
        return "unknown_contract_reference"
    if source != "chainlink_twap":
        return "proxy_or_missing"
    return "source_aligned"


def inspect(db, now, max_age=60):
    assets = {}
    for coin in COINS:
        row = db.execute("""SELECT m.payload,s.payload,s.ts FROM markets m
            JOIN snapshots s ON s.market=m.id
            WHERE json_extract(m.payload,'$.coin')=?
              AND json_extract(m.payload,'$.start')<=?
              AND json_extract(m.payload,'$.end')>?
              AND s.ts<=? ORDER BY s.ts DESC LIMIT 1""", (coin, now, now, now)).fetchone()
        if not row:
            assets[coin] = {"status": "missing"}
            continue
        market, snapshot, ts = json.loads(row[0]), json.loads(row[1]), row[2]
        source = snapshot.get("reference_source")
        status = "stale" if now-ts > max_age else classify(coin, market.get("rules"), source)
        assets[coin] = {"status": status, "source": source, "book_age_seconds": now-ts}
    return {"as_of": now, "assets": assets,
            "all_source_aligned": all(v["status"] == "source_aligned" for v in assets.values()),
            "warning": "Matching source labels do not prove exact settlement sampling or timely receipt."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        result = inspect(db, time.time())
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

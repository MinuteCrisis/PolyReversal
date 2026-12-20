"""Import a selected Aliplayer BBO shard into an isolated research database.
Gamma provides independent resolved outcomes and token mappings. No depth is inferred.
"""
import argparse
import hashlib
import json
import sqlite3
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb

def fetch(market):
    for attempt in range(3):
        try:
            with urllib.request.urlopen("https://gamma-api.polymarket.com/markets/" + market, timeout=30) as response:
                return market, json.load(response)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("parquet")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    dest = Path(a.output)
    if dest.exists():
        raise FileExistsError(dest)
    source = Path(a.parquet)
    with source.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    with duckdb.connect() as d:
        rows = d.execute("""SELECT ts_ms,market_id,token_id,outcome,best_bid,best_ask,
          best_bid_size,best_ask_size,local_recv_ts_ns FROM read_parquet(?,hive_partitioning=false)""",
          [str(source)]).fetchall()
    ids = sorted({r[1] for r in rows})
    with ThreadPoolExecutor(max_workers=4) as pool:
        metadata = dict(pool.map(fetch, ids))
    markets = {}
    for mid, m in metadata.items():
        sides = json.loads(m.get("outcomes") or "[]")
        tokens = json.loads(m.get("clobTokenIds") or "[]")
        prices = json.loads(m.get("outcomePrices") or "[]")
        if (str(m.get("id")) != mid or not m.get("closed") or
            m.get("umaResolutionStatus") != "resolved" or len(sides) != 2 or
            len(tokens) != 2 or len(prices) != 2 or set(sides) != {"Up","Down"} or
            sorted(map(float, prices)) != [0.,1.] or "updown-15m-" not in m.get("slug","")):
            continue
        markets[mid] = (dict(zip(sides, tokens)), sides[list(map(float, prices)).index(1.)])
    accepted = []
    rejected = 0
    for r in rows:
        ts, mid, token, side, bid, ask, bs, az, recv = r
        if (mid not in markets or markets[mid][0].get(side) != token or
            bid is None or ask is None or not 0 <= bid <= ask <= 1 or
            bs is None or az is None or bs < 0 or az < 0 or recv is None):
            rejected += 1
            continue
        accepted.append(r)
    with sqlite3.connect(dest) as db:
        db.executescript("""CREATE TABLE provenance(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE markets(market_id TEXT PRIMARY KEY, outcome TEXT, raw_gamma_json TEXT);
        CREATE TABLE quotes(ts_ms INTEGER,market_id TEXT,token_id TEXT,side TEXT,
         bid REAL,ask REAL,bid_size REAL,ask_size REAL,local_recv_ts_ns INTEGER);
        CREATE INDEX quotes_time ON quotes(local_recv_ts_ns);""")
        db.executemany("INSERT INTO provenance VALUES (?,?)", [
          ("source_file",str(source)),("source_sha256",sha),
          ("metadata_source","https://gamma-api.polymarket.com/markets/{id}"),
          ("fees","unknown; specify explicit research assumptions"),
          ("scope","BBO only; no queue or deeper levels")])
        db.executemany("INSERT INTO markets VALUES (?,?,?)",[(mid,v[1],json.dumps(metadata[mid]))
          for mid,v in markets.items()])
        db.executemany("INSERT INTO quotes VALUES (?,?,?,?,?,?,?,?,?)",accepted)
    print(json.dumps({"source_sha256":sha,"input_rows":len(rows),"verified_markets":len(markets),
                     "accepted":len(accepted),"rejected":rejected}))

if __name__ == "__main__":
    main()

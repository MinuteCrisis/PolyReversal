"""Import public BTC/ETH top-of-book recordings with verified outcomes."""
import argparse
import concurrent.futures
import json
import shutil
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .import_hf import resolved_market
from .store import Store

REVISION = "869052227ffa4a07413c2295425dc852c10cce8b"
FILES = ("pm_btc_eth_5m_15m_20260806T104307Z_0000.db.zst",
         "pm_btc_eth_5m_15m_20260808T190001Z_0001.db.zst",
         "pm_btc_eth_5m_15m_20260811T040001Z_0002.db.zst",
         "pm_btc_eth_5m_15m_20260813T123001Z_0003.db.zst",
         "pm_btc_eth_5m_15m_20260816T024502Z_0004.db.zst")
BASE = ("https://raw.githubusercontent.com/gensx-x1/polymarket-btc-eth-updown-data/"
        + REVISION + "/databases/")


def download(directory):
    import zstandard
    directory.mkdir(parents=True, exist_ok=True)
    def fetch(name):
        output = directory/name[:-4]
        if output.exists():
            return
        compressed = directory/name
        if not compressed.exists():
            temp = directory/(name+".part")
            with urllib.request.urlopen(BASE+name, timeout=180) as response, temp.open("wb") as f:
                shutil.copyfileobj(response, f)
            temp.replace(compressed)
        temp = directory/(name+".db.part")
        with compressed.open("rb") as source, temp.open("wb") as target:
            zstandard.ZstdDecompressor().copy_stream(source, target)
        temp.replace(output)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch, FILES))


def metadata_batch(slugs):
    query = urllib.parse.urlencode([("closed", "true"), ("limit", "100")] + [("slug", s) for s in slugs])
    for attempt in range(5):
        try:
            with urllib.request.urlopen("https://gamma-api.polymarket.com/markets?"+query, timeout=60) as r:
                return json.load(r)
        except OSError:
            if attempt == 4:
                raise
            time.sleep(2**attempt)


def import_books(directory, destination, fee_rate=.05, stride=5):
    if not 0 <= fee_rate <= 1 or stride <= 0:
        raise ValueError("Invalid fee or sampling stride")
    files = sorted(directory.glob("*.db"))
    slugs = set()
    for path in files:
        with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as src:
            slugs.update(r[0] for r in src.execute("SELECT DISTINCT slug FROM ticks WHERE window_s=900"))
    cache = directory/"gamma-resolutions.json"
    meta = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    missing = sorted(slugs-set(meta))
    batches = [missing[i:i+40] for i in range(0, len(missing), 40)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for batch in pool.map(metadata_batch, batches):
            for m in batch:
                if m.get("slug") in slugs:
                    meta[m["slug"]] = m
    cache.write_text(json.dumps(meta), encoding="utf-8")
    store = Store(destination)
    counts = {"markets": 0, "snapshots": 0, "unresolved": 0}
    registered = set()
    last = {}
    try:
        for path in files:
            with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as src:
                query = """SELECT ts_ms,asset,slug,window_start,window_end,up_bid,up_ask,
                           up_bid_sz,up_ask_sz,down_bid,down_ask,down_bid_sz,down_ask_sz
                           FROM ticks WHERE window_s=900 AND ok=1 ORDER BY slug,ts_ms"""
                for t, coin, slug, start, end, ub, ua, ubs, uas, db, da, dbs, das in src.execute(query):
                    resolved = resolved_market(meta.get(slug))
                    if not resolved:
                        continue
                    market = meta[slug]["conditionId"]
                    ts = t/1000
                    if (not start <= ts < end or any(x is None for x in (ub,ua,ubs,uas,db,da,dbs,das))
                            or not (0 < ub <= ua < 1 and 0 < db <= da < 1 and min(ubs,uas,dbs,das) > 0)):
                        continue
                    if ts-last.get(market, float("-inf")) < stride:
                        continue
                    last[market] = ts
                    if market not in registered:
                        store.market({"market": market, "coin": coin, "start": start, "end": end,
                                      "slug": slug, "source": "gensx-x1"})
                        # Conservative label delay because the source omits resolution timestamps.
                        store.db.execute("UPDATE markets SET outcome=?,resolved_at=? WHERE id=?",
                                         (resolved[1], end+86400, market))
                        registered.add(market)
                        counts["markets"] += 1
                    def book(bid, ask, bid_size, ask_size):
                        return {"bids": [{"price": bid, "size": bid_size}],
                                "asks": [{"price": ask, "size": ask_size}]}
                    row = {"market": market, "coin": coin, "ts": ts, "start": start, "end": end,
                           "fee_rate": fee_rate, "underlying": None,
                           "up": book(ub,ua,ubs,uas), "down": book(db,da,dbs,das)}
                    store.db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)",
                                     (market, ts, json.dumps(row, separators=(",", ":"))))
                    counts["snapshots"] += 1
            store.db.commit()
        counts["unresolved"] = sum(not resolved_market(meta.get(s)) for s in slugs)
    finally:
        store.close()
    return counts


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--directory", type=Path, default=Path("data/gensx"))
    p.add_argument("--db", default="data/historical-gensx.sqlite")
    p.add_argument("--download", action="store_true")
    p.add_argument("--stride", type=float, default=5)
    p.add_argument("--fee-rate", type=float, default=.05)
    args = p.parse_args()
    if args.download:
        download(args.directory)
    print(json.dumps(import_books(args.directory, args.db, args.fee_rate, args.stride), indent=2))


if __name__ == "__main__":
    main()

"""Import Marketlens compact BTC 15-minute books for accelerated research."""
import argparse
import csv
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .store import Store

COMMIT = "930f7be8eeb99f3991ed387d1c37af67ea2ea24b"
FOLDER = "bitcoin-5m-15m-hourly-2026-06-15"
BASE = ("https://raw.githubusercontent.com/marketlenstrade/polymarket-historical-data/"
        + COMMIT + "/" + FOLDER + "/")


def download(directory):
    directory.mkdir(parents=True, exist_ok=True)
    def fetch(name):
        path = directory/name
        if path.exists():
            return
        for attempt in range(4):
            try:
                with urllib.request.urlopen(BASE+name, timeout=40) as response:
                    data = response.read()
                path.write_bytes(data)
                return
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(attempt+1)
    fetch("markets.csv")
    with (directory/"markets.csv").open(encoding="utf-8", newline="") as f:
        markets = [r for r in csv.DictReader(f) if r["series"] == "btc-up-or-down-15m"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(fetch, (r["file"] for r in markets)))


def stamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def update_book(book, event):
    kind, _, price, size, side, _, _, bids, asks = event
    if kind == "snapshot":
        for direction, raw in (("BUY", bids), ("SELL", asks)):
            levels = json.loads(raw or "[]")
            book[direction] = {float(x["price"]): float(x["size"]) for x in levels
                               if 0 < float(x["price"]) < 1 and float(x["size"]) > 0}
        return True
    if kind == "delta" and side in book and price is not None and size is not None and 0 < price < 1:
        if size > 0:
            book[side][price] = size
            # The archive notes that missing removals can leave a crossed book.
            # Retain the side updated most recently.
            other = "SELL" if side == "BUY" else "BUY"
            crossed = [p for p in book[other] if
                       (p <= price if side == "BUY" else p >= price)]
            for p in crossed:
                del book[other][p]
        else:
            book[side].pop(price, None)
    return False


def export_book(book, depth=10):
    def levels(side, reverse):
        return [{"price": p, "size": q} for p,q in
                sorted(book[side].items(), reverse=reverse)[:depth]]
    up = {"bids": levels("BUY", True), "asks": levels("SELL", False)}
    if not up["bids"] or not up["asks"] or up["bids"][0]["price"] >= up["asks"][0]["price"]:
        return None
    def mirror(levels):
        return [{"price": round(1-x["price"], 8), "size": x["size"]} for x in levels]
    return up, {"bids": mirror(up["asks"]), "asks": mirror(up["bids"])}


def reconstruct(events, start, end, step=2):
    """Sample reconstructed books on a fixed grid without reading future events."""
    book = {"BUY": {}, "SELL": {}}
    ready = False
    tick = start
    for event in events:
        ts = event[1]/1000
        if ts >= end:
            break
        while tick < ts and tick < end:
            state = export_book(book) if ready else None
            if state:
                yield tick, *state
            tick += step
        if update_book(book, event):
            ready = True
    while tick < end:
        state = export_book(book) if ready else None
        if state:
            yield tick, *state
        tick += step


def import_data(directory, destination, fee_rate=.05):
    import duckdb
    if not 0 <= fee_rate <= 1:
        raise ValueError("Invalid assumed fee")
    with (directory/"markets.csv").open(encoding="utf-8", newline="") as f:
        markets = [r for r in csv.DictReader(f) if r["series"] == "btc-up-or-down-15m"]
    db = duckdb.connect()
    store = Store(destination)
    count = 0
    try:
        for r in sorted(markets, key=lambda x: x["open_time"]):
            start, end = stamp(r["open_time"]), stamp(r["close_time"])
            market = r["condition_id"]
            if r["outcomes"] != "Up|Down" or r["winning_outcome"].upper() not in ("UP", "DOWN"):
                continue
            path = directory/r["file"]
            events = db.execute("""SELECT event_type,t,price,size,side,trade_id,is_reseed,bids,asks
                FROM read_parquet(?, file_row_number=true)
                WHERE event_type IN ('snapshot','delta') ORDER BY t,file_row_number""", [str(path)]).fetchall()
            store.market({"market": market, "coin": "BTC", "start": start, "end": end,
                          "slug": r["question"], "source": "Marketlens"})
            with store.db:
                store.db.execute("UPDATE markets SET outcome=?,resolved_at=? WHERE id=?",
                                 (r["winning_outcome"].upper(), stamp(r["resolved_at"]), market))
            for ts, up, down in reconstruct(events, start, end):
                row = {"market": market, "coin": "BTC", "ts": ts, "start": start, "end": end,
                       "fee_rate": fee_rate, "underlying": None, "up": up, "down": down}
                # Batch writes to avoid a transaction for every sample.
                store.db.execute("INSERT OR IGNORE INTO snapshots VALUES (?,?,?)",
                                 (market, ts, json.dumps(row, separators=(",", ":"))))
                count += 1
            store.db.commit()
    finally:
        store.close()
        db.close()
    return {"markets": len(markets), "snapshots": count, "assumed_fee_rate": fee_rate}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--directory", type=Path, default=Path("data/marketlens-2026-06-15"))
    p.add_argument("--db", default="data/historical-marketlens.sqlite")
    p.add_argument("--download", action="store_true")
    p.add_argument("--fee-rate", type=float, default=.05)
    args = p.parse_args()
    if args.download:
        download(args.directory)
    print(json.dumps(import_data(args.directory, args.db, args.fee_rate), indent=2))


if __name__ == "__main__":
    main()

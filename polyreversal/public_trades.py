"""Capture public market trade prints into a standalone SQLite research store."""
import argparse
import asyncio
import hashlib
import json
import logging
import sqlite3
import time
from contextlib import closing
from decimal import Decimal, InvalidOperation

URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
log = logging.getLogger(__name__)


def ensure_print_table(db):
    db.executescript("""CREATE TABLE IF NOT EXISTS public_trade_prints (
        id TEXT PRIMARY KEY, market TEXT NOT NULL, asset_id TEXT NOT NULL,
        timestamp_ms INTEGER NOT NULL, received_ms INTEGER NOT NULL,
        price TEXT NOT NULL, size TEXT NOT NULL, side TEXT NOT NULL, transaction_hash TEXT);
        CREATE INDEX IF NOT EXISTS public_prints_asset_time
        ON public_trade_prints(asset_id,timestamp_ms);""")


def record_batch(db, events, received_ms):
    """Persist public trade events in one transaction on the collector connection."""
    rows = []
    for event in events:
        try:
            row = parse_print(event, received_ms)
        except ValueError:
            log.warning("Rejected malformed trade print")
            continue
        if row:
            rows.append(row)
    if not rows:
        return 0
    with db:
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO public_trade_prints VALUES (?,?,?,?,?,?,?,?,?)", rows)
        return db.total_changes-before


def parse_print(event, received_ms):
    if not isinstance(event, dict) or event.get("event_type") != "last_trade_price":
        return None
    try:
        market, asset = event["market"], event["asset_id"]
        side = event["side"].upper()
        stamp = int(event["timestamp"])
        price, size = Decimal(str(event["price"])), Decimal(str(event["size"]))
        tx = event.get("transaction_hash") or None
        if (not isinstance(market, str) or not market or not isinstance(asset, str) or not asset
                or side not in ("BUY", "SELL") or stamp <= 0 or received_ms <= 0
                or not price.is_finite() or not size.is_finite()
                or not 0 < price < 1 or size <= 0 or (tx is not None and not isinstance(tx, str))):
            raise ValueError("Invalid trade print")
        price, size = format(price.normalize(), "f"), format(size.normalize(), "f")
    except (KeyError, TypeError, AttributeError, InvalidOperation, OverflowError) as exc:
        raise ValueError("Malformed trade print") from exc
    identity = [market, asset, stamp, price, size, side, tx]
    key = hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
    return (key, market, asset, stamp, int(received_ms), price, size, side, tx)


class TradeStore:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        ensure_print_table(self.db)

    def record(self, event, received_ms):
        row = parse_print(event, received_ms)
        if row is None:
            return False
        with self.db:
            cursor = self.db.execute("INSERT OR IGNORE INTO public_trade_prints VALUES (?,?,?,?,?,?,?,?,?)", row)
        return cursor.rowcount == 1

    def close(self):
        self.db.close()


async def capture(store, assets):
    import websockets
    delay = 1
    while True:
        try:
            async with websockets.connect(URL, open_timeout=20, ping_interval=None) as ws:
                await ws.send(json.dumps({"assets_ids": assets, "type": "market"}))
                delay = 1
                async def heartbeat():
                    while True:
                        await asyncio.sleep(10)
                        await ws.send("PING")
                task = asyncio.create_task(heartbeat())
                try:
                    async for raw in ws:
                        if raw == "PONG":
                            continue
                        data = json.loads(raw)
                        received = time.time_ns()//1_000_000
                        for event in data if isinstance(data, list) else [data]:
                            try:
                                store.record(event, received)
                            except ValueError:
                                log.warning("Rejected malformed public trade print")
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("Public trade feed disconnected: %s", exc)
        await asyncio.sleep(delay)
        delay = min(30, delay*2)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/public-trades.sqlite")
    p.add_argument("--assets", nargs="+", help="Public outcome token IDs")
    p.add_argument("--reconcile", help="Compare against another local print capture database")
    a = p.parse_args()
    if a.reconcile:
        print(json.dumps(reconcile(a.db, a.reconcile), indent=2))
        return
    if not a.assets:
        p.error("--assets is required for capture")
    logging.basicConfig(level=logging.INFO)
    store = TradeStore(a.db)
    try:
        asyncio.run(capture(store, list(dict.fromkeys(a.assets))))
    except KeyboardInterrupt:
        pass
    finally:
        store.close()


def reconcile(left, right):
    """Compare observed fingerprints without treating either feed as complete."""
    from pathlib import Path
    def ids(path):
        with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
            return {row[0] for row in db.execute("SELECT id FROM public_trade_prints")}
    a, b = ids(left), ids(right)
    return {"left": len(a), "right": len(b), "matched": len(a & b),
            "left_only": len(a-b), "right_only": len(b-a),
            "warning": "Fingerprint comparison cannot prove completeness or unique executions."}


if __name__ == "__main__":
    main()

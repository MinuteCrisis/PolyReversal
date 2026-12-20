import asyncio
import json
import logging
import time
from .collector import discover, resolve, COINS
from .models import Snapshot

log = logging.getLogger(__name__)
URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"


class LocalBooks:
    def __init__(self):
        self.books = {}

    def apply(self, event):
        kind = event.get("event_type")
        if kind == "book":
            asset = event["asset_id"]
            old = self.books.get(asset)
            if (old and old["epoch"] == event.get("epoch") and old["seq"] is not None
                    and event.get("seq") is not None and event["seq"] < old["seq"]):
                return
            self.books[asset] = {
                "BUY": {float(x["price"]): float(x["size"]) for x in event["bids"]},
                "SELL": {float(x["price"]): float(x["size"]) for x in event["asks"]},
                "epoch": event.get("epoch"), "seq": event.get("seq"), "received": time.time()}
        elif kind == "price_change":
            groups = {}
            for x in event.get("price_changes", []):
                groups.setdefault(x["asset_id"], []).append(x)
            for asset, changes in groups.items():
                b = self.books.get(asset)
                if b is None:
                    continue
                seq, epoch = changes[0].get("seq"), changes[0].get("epoch")
                if b["seq"] is not None and (seq is None or epoch != b["epoch"] or seq > b["seq"]+1):
                    raise ValueError("Book sequence gap; reconnect for fresh snapshots")
                if seq is not None and b["seq"] is not None and seq <= b["seq"]:
                    continue
                for x in changes:
                    levels = b[x["side"]]
                    price, size = float(x["price"]), float(x["size"])
                    if size:
                        levels[price] = size
                    else:
                        levels.pop(price, None)
                b.update(seq=seq, epoch=epoch, received=time.time())

    def export(self, asset):
        b = self.books[asset]
        return {"bids": [{"price": p, "size": q} for p, q in b["BUY"].items() if 0 < p < 1 and q > 0],
                "asks": [{"price": p, "size": q} for p, q in b["SELL"].items() if 0 < p < 1 and q > 0]}


async def stream(store, interval=2, coins=COINS):
    import websockets
    delay = 1
    while True:
        try:
            markets = await asyncio.to_thread(discover, coins)
            if not markets:
                raise ValueError("No eligible markets discovered")
            for m in markets:
                store.market(m)
            ids = [m[k] for m in markets for k in ("up_id", "down_id")]
            books = LocalBooks()
            last = {}
            async with websockets.connect(URL, open_timeout=20, ping_interval=None) as ws:
                await ws.send(json.dumps({"assets_ids": ids, "type": "market"}))
                delay = 1
                async def heartbeat():
                    while True:
                        await asyncio.sleep(10)
                        await ws.send("PING")
                task = asyncio.create_task(heartbeat())
                next_resolution = 0
                try:
                    while time.time() < min(m["end"] for m in markets):
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=5)
                        except TimeoutError:
                            continue
                        if raw == "PONG":
                            continue
                        data = json.loads(raw)
                        for event in data if isinstance(data, list) else [data]:
                            books.apply(event)
                        now = time.time()
                        for m in markets:
                            a, b = m["up_id"], m["down_id"]
                            if a not in books.books or b not in books.books or now-last.get(a, 0) < interval:
                                continue
                            if now - min(books.books[a]["received"], books.books[b]["received"]) > 15:
                                continue
                            if not m["start"] <= now < m["end"]:
                                continue
                            row = {k: m[k] for k in ("market", "coin", "start", "end", "fee_rate")}
                            row.update(ts=now, up=books.export(a), down=books.export(b))
                            Snapshot.parse(row)
                            store.snapshot(row)
                            last[a] = now
                        if now >= next_resolution:
                            next_resolution = now+30
                            for old in store.unresolved()[:10]:
                                try:
                                    result = await asyncio.to_thread(resolve, old["slug"])
                                    if result and result[1] in ("UP", "DOWN"):
                                        store.outcome(*result)
                                except (OSError, ValueError):
                                    log.warning("Resolution lookup failed for %s", old["slug"])
                finally:
                    task.cancel()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("Stream reconnecting after error: %s", e)
            await asyncio.sleep(delay)
            delay = min(30, delay*2)

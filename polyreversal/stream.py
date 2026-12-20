import asyncio
import json
import logging
import sqlite3
import time
from itertools import groupby
from .collector import discover, resolve_market, attach_minimums, record_books, request, CLOB, COINS, refresh_openings, tick_metadata
from .models import Snapshot
from .public_trades import ensure_print_table, record_batch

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
                "epoch": event.get("epoch"), "seq": event.get("seq"), "received": time.time(),
                "tick_size": event.get("tick_size", old.get("tick_size") if old else None)}
        elif kind == "tick_size_change":
            book = self.books.get(event.get("asset_id"))
            if book is not None and event.get("new_tick_size") is not None:
                book["tick_size"] = event["new_tick_size"]
        elif kind == "price_change":
            groups = {}
            for x in event.get("price_changes", []):
                groups.setdefault(x["asset_id"], []).append(x)
            for asset, changes in groups.items():
                b = self.books.get(asset)
                if b is None:
                    continue
                # One message can contain several consecutive sequences per asset.
                for (epoch, seq), group in groupby(changes, key=lambda x: (x.get("epoch"), x.get("seq"))):
                    if b["seq"] is not None and (seq is None or epoch != b["epoch"] or seq > b["seq"]+1):
                        raise ValueError("Book sequence gap; reconnect for fresh snapshots")
                    if seq is not None and b["seq"] is not None and seq <= b["seq"]:
                        continue
                    for x in group:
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


async def resolve_pending(store):
    """Resolve independently of book processing, with bounded network concurrency."""
    semaphore = asyncio.Semaphore(3)
    async def one(m):
        async with semaphore:
            try:
                result = await asyncio.to_thread(resolve_market, m, 1)
                if result and result[1] in ("UP", "DOWN"):
                    store.outcome(*result)
            except (OSError, ValueError):
                log.warning("Resolution lookup failed for %s", m["slug"])
    await asyncio.gather(*(one(m) for m in store.unresolved()))


async def stream(store, interval=2, coins=COINS, capture_prints=False):
    import websockets
    if capture_prints:
        try:
            ensure_print_table(store.db)
        except sqlite3.Error:
            log.exception("Trade capture unavailable; continuing book collection")
            capture_prints = False
    delay = 1
    while True:
        markets = []
        try:
            cached = [m for m in store.current_markets(time.time())
                      if m["coin"] in coins and all(k in m for k in ("up_id", "down_id"))]
            if cached:
                try:
                    cached = await asyncio.to_thread(attach_minimums, cached)
                except (OSError, ValueError, KeyError, TypeError):
                    if any("min_up" not in m or "min_down" not in m for m in cached):
                        cached = []
                    else:
                        for m in cached:
                            m.pop("tick_up", None)
                            m.pop("tick_down", None)
            if {m["coin"] for m in cached} == set(coins):
                markets = cached
            else:
                found = await asyncio.to_thread(discover, coins)
                by_coin = {m["coin"]: m for m in cached}
                by_coin.update({m["coin"]: m for m in found})
                markets = list(by_coin.values())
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
                resolution_task = None
                discovery_task = None
                opening_task = None
                next_opening = 0
                next_discovery = time.time()+30
                try:
                    while time.time() < min(m["end"] for m in markets):
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=5)
                        except TimeoutError:
                            continue
                        if raw == "PONG":
                            continue
                        data = json.loads(raw)
                        events = data if isinstance(data, list) else [data]
                        if capture_prints:
                            try:
                                record_batch(store.db, events, time.time_ns()//1_000_000)
                            except sqlite3.Error:
                                log.exception("Trade capture write failed; continuing book collection")
                        for event in events:
                            books.apply(event)
                        now = time.time()
                        if discovery_task is not None and discovery_task.done():
                            try:
                                found = discovery_task.result()
                                known = {m["coin"] for m in markets}
                                added = [m for m in found if m["coin"] not in known
                                         and m["end"] == markets[0]["end"] and now < m["end"]]
                                if added:
                                    await ws.send(json.dumps({"operation": "subscribe",
                                        "assets_ids": [m[k] for m in added for k in ("up_id", "down_id")]}))
                                    for m in added:
                                        store.market(m)
                                    markets.extend(added)
                            except (OSError, ValueError, KeyError):
                                log.warning("Partial market discovery failed")
                            discovery_task = None
                        missing = tuple(c for c in coins if c not in {m["coin"] for m in markets})
                        if missing and discovery_task is None and now >= next_discovery:
                            next_discovery = now+30
                            discovery_task = asyncio.create_task(asyncio.to_thread(discover, missing))
                        if opening_task is not None and opening_task.done():
                            try:
                                openings = opening_task.result()
                                for m in markets:
                                    if m["market"] in openings:
                                        m["reference_opening"] = openings[m["market"]]
                                        store.market(m)
                            except (OSError, ValueError, KeyError):
                                log.warning("Opening metadata refresh failed")
                            opening_task = None
                        need_opening = [m for m in markets if "reference_opening" not in m]
                        if need_opening and opening_task is None and now >= next_opening:
                            next_opening = now+30
                            opening_task = asyncio.create_task(asyncio.to_thread(refresh_openings, need_opening))
                        for m in markets:
                            a, b = m["up_id"], m["down_id"]
                            if a not in books.books or b not in books.books or now-last.get(a, 0) < interval:
                                continue
                            if now - min(books.books[a]["received"], books.books[b]["received"]) > 15:
                                continue
                            if not m["start"] <= now < m["end"]:
                                continue
                            row = {k: m[k] for k in ("market", "coin", "start", "end", "fee_rate")}
                            row.update(min_up=m["min_up"], min_down=m["min_down"])
                            row.update(tick_metadata(books.books[a].get("tick_size") or m.get("tick_up"),
                                                     books.books[b].get("tick_size") or m.get("tick_down")))
                            row.update(ts=now, up=books.export(a), down=books.export(b))
                            Snapshot.parse(row)
                            store.snapshot(row)
                            last[a] = now
                        if now >= next_resolution:
                            next_resolution = now+30
                            if resolution_task is None or resolution_task.done():
                                resolution_task = asyncio.create_task(resolve_pending(store))
                finally:
                    if opening_task is not None:
                        opening_task.cancel()
                        try:
                            await opening_task
                        except asyncio.CancelledError:
                            pass
                    task.cancel()
                    if discovery_task is not None:
                        discovery_task.cancel()
                    if resolution_task is not None:
                        resolution_task.cancel()
                        try:
                            await resolution_task
                        except asyncio.CancelledError:
                            pass
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("Stream reconnecting after error: %s", e)
            # A fresh, timestamp-validated REST book can sustain paper research
            # during websocket outages. Never synthesize missing observations.
            until = min(time.time()+30, min((m["end"] for m in markets), default=0))
            while markets and time.time() < until:
                try:
                    ids = [{"token_id": m[k]} for m in markets for k in ("up_id", "down_id")]
                    fetched = await asyncio.to_thread(request, CLOB+"/books", ids)
                    record_books(markets, fetched, store)
                except asyncio.CancelledError:
                    raise
                except Exception as fallback_error:
                    log.warning("REST book fallback failed: %s", fallback_error)
                    break
                await asyncio.sleep(min(max(interval, 5), max(0, until-time.time())))
            await asyncio.sleep(delay)
            delay = min(30, delay*2)

import asyncio
import json
import logging
import math
import os
import time
from datetime import datetime

log = logging.getLogger(__name__)


def chainlink_update(data, sequences, coins):
    """Accept only live, source-verified TWAP updates from one connection."""
    if not isinstance(data, dict) or "op" in data:
        return None
    channel = data.get("channel")
    if channel != "price.crypto.twap":
        return None
    seq = data.get("seq")
    previous = sequences.get(channel)
    if data.get("dropped") or (previous is not None and seq != previous+1):
        raise ValueError("PolyBolt sequence gap; reconnect for fresh snapshot")
    if not isinstance(seq, int):
        raise ValueError("Missing PolyBolt sequence")
    sequences[channel] = seq
    if data.get("snapshot"):
        return None
    x = data["payload"]
    if (x.get("source") != "chainlink" or x.get("window_seconds") != 60
            or x.get("is_carried_forward")):
        return None
    symbol = x["symbol"].lower()
    allowed = {c.lower()+"usd": c for c in coins}
    if symbol not in allowed:
        return None
    stamp = x["timestamp"]
    ts = float(stamp)/1000 if isinstance(stamp, (int, float)) else datetime.fromisoformat(
        stamp.replace("Z", "+00:00")).timestamp()
    price = float(x.get("full_accuracy_value", x["value"]))
    if not math.isfinite(ts) or not math.isfinite(price) or price <= 0:
        raise ValueError("Invalid Chainlink TWAP point")
    return allowed[symbol], ts, price


def chainlink_snapshot(data, coins, received):
    """Decode historical TWAP points, preserving their separate receipt time."""
    if (not isinstance(data, dict) or data.get("channel") != "price.crypto.twap"
            or data.get("snapshot") is not True or "op" in data):
        return []
    payload = data.get("payload") or {}
    allowed = {c.lower()+"usd": c for c in coins}
    coin = allowed.get(str(payload.get("symbol", "")).lower())
    if not coin or payload.get("source") != "chainlink" or payload.get("window_seconds") != 60:
        return []
    points = []
    for point in payload.get("data", []):
        try:
            if point.get("is_carried_forward"):
                continue
            stamp = point["timestamp"]
            ts = float(stamp)/1000 if isinstance(stamp, (int, float)) else datetime.fromisoformat(
                stamp.replace("Z", "+00:00")).timestamp()
            price = float(point.get("full_accuracy_value", point.get("value")))
            if math.isfinite(ts) and math.isfinite(price) and 0 < ts <= received and price > 0:
                points.append((coin, ts, price))
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            continue
    return points


async def binance_openings(store, coins):
    """Capture the current Binance spot candle open when it becomes available."""
    from .collector import request
    captured = set()
    previous_start = None
    while True:
        start = int(time.time())//900*900
        if start != previous_start:
            captured.clear()
            previous_start = start
        semaphore = asyncio.Semaphore(3)
        async def one(coin):
            async with semaphore:
                try:
                    url = ("https://api.binance.com/api/v3/klines?symbol="+coin+
                           "USDT&interval=1m&startTime="+str(start*1000)+"&limit=1")
                    candles = await asyncio.to_thread(request, url, None, 1)
                    if candles and int(candles[0][0]) == start*1000:
                        store.reference_opening(coin, "binance_spot", start, time.time(), float(candles[0][1]))
                        captured.add(coin)
                except (OSError, ValueError, IndexError):
                    log.warning("Binance opening unavailable for %s", coin)
        await asyncio.gather(*(one(c) for c in coins if c not in captured))
        await asyncio.sleep(15 if len(captured) < len(coins) else max(1, start+900-time.time()))


async def feed(store, provider, coins):
    import websockets
    if provider == "binance":
        streams = "/".join(f"{c.lower()}usdt@trade" for c in coins)
        url = "wss://stream.binance.com:9443/stream?streams="+streams
    else:
        for key in ("POLY_API_KEY", "POLY_API_SECRET", "POLY_API_PASSPHRASE", "CHAINLINK_API_KEY"):
            if not os.environ.get(key):
                raise ValueError(f"Set {key} in the environment for PolyBolt access")
        url = "wss://ws-live-v2.polymarket.com/ws"
    delay = 1
    last_sample = {}
    while True:
        try:
            async with websockets.connect(url, open_timeout=20) as ws:
                if provider == "chainlink":
                    await ws.send(json.dumps({"op":"auth", "rid":"auth", "auth":{
                        "apiKey":os.environ["POLY_API_KEY"], "secret":os.environ["POLY_API_SECRET"],
                        "passphrase":os.environ["POLY_API_PASSPHRASE"]}, "chainlink_api_key":os.environ["CHAINLINK_API_KEY"]}))
                    auth = json.loads(await ws.recv())
                    if auth.get("op") != "authed":
                        raise ValueError("PolyBolt authentication was not acknowledged")
                    subscriptions = [{"channel":"price.crypto.twap", "filter":{
                        "symbol":c.lower()+"usd", "window_seconds":60, "provider":"chainlink"}} for c in coins]
                    await ws.send(json.dumps({"op":"subscribe", "rid":"sub", "subscriptions":subscriptions}))
                delay = 1
                sequences = {}
                async for raw in ws:
                    data = json.loads(raw)
                    if provider == "binance":
                        x = data.get("data", {})
                        if x.get("e") == "trade":
                            coin = x["s"].removesuffix("USDT")
                            ts = x["T"]/1000
                            if ts-last_sample.get(coin, 0) >= 1:
                                store.reference_price(coin, "binance_spot", ts, float(x["p"]))
                                last_sample[coin] = ts
                    elif provider == "chainlink":
                        if data.get("op") == "error":
                            raise ValueError("PolyBolt subscription rejected: "+str(data.get("code")))
                        update = chainlink_update(data, sequences, coins)
                        if data.get("snapshot"):
                            received = time.time()
                            store.reference_batch("chainlink_twap", chainlink_snapshot(data, coins, received), received)
                        if update:
                            coin, ts, price = update
                            store.reference_price(coin, "chainlink_twap", ts, price)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("Reference feed disconnected: %s", e)
            await asyncio.sleep(delay)
            delay = min(30, delay*2)

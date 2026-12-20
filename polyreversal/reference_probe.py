"""Read-only authenticated PolyBolt TWAP connectivity probe."""
import argparse
import asyncio
import json
import os
import time

from .collector import COINS
from .feeds import chainlink_update

KEYS = ("POLY_API_KEY", "POLY_API_SECRET", "POLY_API_PASSPHRASE", "CHAINLINK_API_KEY")
URL = "wss://ws-live-v2.polymarket.com/ws"


def missing_keys(env):
    return [key for key in KEYS if not env.get(key)]


def auth_frame(env):
    if missing_keys(env):
        raise ValueError("Missing environment credentials")
    return {"op": "auth", "rid": "probe-auth", "auth": {
        "apiKey": env["POLY_API_KEY"], "secret": env["POLY_API_SECRET"],
        "passphrase": env["POLY_API_PASSPHRASE"]},
        "chainlink_api_key": env["CHAINLINK_API_KEY"]}


def subscribe_frame(coins):
    return {"op": "subscribe", "rid": "probe-sub", "subscriptions": [
        {"channel": "price.crypto.twap", "filter": {"symbol": c.lower()+"usd",
         "window_seconds": 60, "provider": "chainlink"}} for c in coins]}


async def probe(env, seconds=30, coins=COINS):
    if seconds <= 0:
        raise ValueError("Timeout must be positive")
    missing = missing_keys(env)
    if missing:
        return {"status": "missing_credentials", "missing": missing}
    import websockets
    observed, sequences = {}, {}
    try:
        async with asyncio.timeout(seconds):
            async with websockets.connect(URL, open_timeout=min(seconds, 15)) as ws:
                await ws.send(json.dumps(auth_frame(env)))
                ack = json.loads(await ws.recv())
                if ack.get("op") != "authed":
                    return {"status": "authentication_rejected"}
                await ws.send(json.dumps(subscribe_frame(coins)))
                async for raw in ws:
                    event = json.loads(raw)
                    if event.get("op") == "error":
                        return {"status": "subscription_rejected", "code": event.get("code")}
                    update = chainlink_update(event, sequences, coins)
                    if update:
                        coin, ts, _ = update
                        age = time.time()-ts
                        if -5 <= age <= 30:
                            observed[coin] = ts
                    if len(observed) == len(set(coins)):
                        break
    except TimeoutError:
        pass
    except Exception as exc:
        return {"status": "connection_or_protocol_error", "error_type": type(exc).__name__,
                "observed": sorted(observed)}
    absent = sorted(set(coins)-set(observed))
    return {"status": "connected" if not absent else "incomplete",
            "observed": sorted(observed), "missing_updates": absent}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=float, default=30)
    a = p.parse_args()
    result = asyncio.run(probe(os.environ, a.seconds))
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["status"] == "connected" else 2)


if __name__ == "__main__":
    main()

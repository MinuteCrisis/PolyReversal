"""Collect public books for reversal research without submitting orders."""
import argparse
import asyncio
import logging
import os
import time
from pathlib import Path

from .collector import COINS
from .feeds import binance_openings, feed
from .store import Store
from .collector_lease import acquire
from .supervisor import exclusive
from .stream import resolve_pending, stream


def validate_reference(provider):
    if provider in ("chainlink", "both"):
        for key in ("POLY_API_KEY", "POLY_API_SECRET", "POLY_API_PASSPHRASE", "CHAINLINK_API_KEY"):
            if not os.environ.get(key):
                raise ValueError(f"Set {key} in the environment for PolyBolt access")


async def collect(store, hours, continuous=False, reference="binance"):
    deadline = store.setting("predictor_deadline")
    if deadline is None:
        deadline = time.time()+hours*3600
        store.set_setting("predictor_started", time.time())
        store.set_setting("predictor_deadline", deadline)
    tasks = [asyncio.create_task(stream(store, 2, COINS, capture_prints=True))]
    if reference in ("binance", "both"):
        tasks.extend((asyncio.create_task(feed(store, "binance", COINS)),
                      asyncio.create_task(binance_openings(store, COINS))))
    if reference in ("chainlink", "both"):
        tasks.append(asyncio.create_task(feed(store, "chainlink", COINS)))
    store.set_setting("predictor_continuous", continuous)
    resolution = None
    try:
        while (continuous or time.time() < deadline) and not store.setting("predictor_stop", False):
            if continuous and deadline-time.time() < 3600:
                deadline = time.time()+86400
                store.set_setting("predictor_deadline", deadline)
            for task in tasks:
                if task.done():
                    task.result()
                    raise RuntimeError("A collection task stopped unexpectedly")
            store.set_setting("predictor_heartbeat", time.time())
            # Resolution can take many network timeouts. Keep the collector's
            # heartbeat and stop handling independent of those requests.
            if resolution is None or resolution.done():
                if resolution is not None:
                    resolution.result()
                resolution = asyncio.create_task(resolve_pending(store))
            await asyncio.sleep(30 if continuous else min(30, max(0, deadline-time.time())))
    finally:
        if resolution is not None:
            resolution.cancel()
            await asyncio.gather(resolution, return_exceptions=True)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        store.set_setting("predictor_status", "stopped")
    # Resolve the final interval after collection ends when the API permits it.
    if not continuous and time.time() >= deadline:
        until = deadline+1200
        while time.time() < until:
            await resolve_pending(store)
            if not store.db.execute("SELECT count(*) FROM markets WHERE outcome IS NULL").fetchone()[0]:
                break
            await asyncio.sleep(30)
        store.set_setting("predictor_status", "finished")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--continuous", action="store_true", help="Collect until stopped")
    p.add_argument("--reference", choices=("binance", "chainlink", "both", "none"), default="binance")
    p.add_argument("--stop", action="store_true")
    p.add_argument("--status", action="store_true")
    args = p.parse_args()
    if args.hours <= 0:
        p.error("--hours must be positive")
    if not args.stop and not args.status:
        try:
            validate_reference(args.reference)
        except ValueError as exc:
            p.error(str(exc))
    store = Store(args.db)
    try:
        if args.stop:
            store.set_setting("predictor_stop", True)
        elif args.status:
            for key in ("predictor_status", "predictor_started", "predictor_deadline", "predictor_heartbeat",
                        "predictor_continuous"):
                print(key, store.setting(key))
            print("snapshots", store.db.execute("SELECT count(*) FROM snapshots").fetchone()[0])
        else:
            handler = logging.FileHandler(Path(args.db).with_suffix(".log"), encoding="utf-8")
            logging.basicConfig(level=logging.WARNING, handlers=[handler])
            path = Path(args.db).resolve()
            # A process lock prevents a stalled collector from resuming after
            # another process has claimed an expired heartbeat lease.
            with exclusive(path.with_suffix(path.suffix+".collector.lock")):
                acquire(store, time.time())
                try:
                    asyncio.run(collect(store, args.hours, args.continuous, args.reference))
                except BaseException:
                    store.set_setting("predictor_status", "interrupted")
                    raise
    finally:
        store.close()


if __name__ == "__main__":
    main()

"""Run a time-limited, read-only live-data paper experiment."""
import argparse
import asyncio
import json
import logging
import time
from pathlib import Path
from .store import Store
from .stream import stream, resolve_pending
from .collector import COINS
from .simulator import Simulator


async def collect_window(store, seconds, coins):
    task = asyncio.create_task(stream(store, 2, coins))
    try:
        end = time.time() + seconds
        while time.time() < end:
            await asyncio.sleep(min(60, max(0, end-time.time())))
            count = store.db.execute("SELECT count(*) FROM snapshots WHERE ts>=?", (end-seconds,)).fetchone()[0]
            print(f"Collecting: {count} snapshots", flush=True)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


async def reconcile(store, seconds):
    end = time.time()+seconds
    while True:
        await resolve_pending(store)
        if time.time() >= end or not store.unresolved():
            return
        await asyncio.sleep(min(30, max(0, end-time.time())))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/live-validation-next.sqlite")
    p.add_argument("--seconds", type=int, default=1200)
    p.add_argument("--settle-wait", type=int, default=120)
    p.add_argument("--output", default="reports/live-validation-next.json")
    args = p.parse_args()
    if args.seconds < 1 or args.settle_wait < 0:
        p.error("Invalid duration")
    logging.basicConfig(level=logging.WARNING)
    store = Store(args.db)
    start = time.time()
    try:
        asyncio.run(collect_window(store, args.seconds, COINS))
        cutoff = time.time()
        asyncio.run(reconcile(store, args.settle_wait))
        rows, outcomes = store.load_all()
        rows = [s for s in rows if start <= s.ts <= cutoff]
        result = Simulator().run(rows, outcomes, as_of=time.time(),
                                 resolution_times=store.resolution_times())
        report = {"source": "public live order books; simulated fills", "start": start, "cutoff": cutoff,
                  "snapshots": len(rows), "markets": len({s.market for s in rows}),
                  "resolved_markets": len({s.market for s in rows if s.market in outcomes}),
                  "paper": result}
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print({k: report[k] for k in ("snapshots", "markets", "resolved_markets")})
        print({k: result[k] for k in ("starting", "ending", "net_profit", "trades")})
        print("Open positions:", len(result["open_positions"]), "Report:", out)
    finally:
        store.close()


if __name__ == "__main__":
    main()

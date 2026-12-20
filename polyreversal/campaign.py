"""Resumable local public-data collection for extended paper validation."""
import argparse
import asyncio
import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from .store import Store
from .stream import stream, resolve_pending
from .collector import COINS
from .feeds import feed, binance_openings
from .simulator import Config, Simulator
from dataclasses import asdict, replace


async def paper_worker(store, started, once=False):
    """Advance independent paper portfolios on the same newly observed books."""
    config = Config()
    saved = store.setting("campaign_paper_config")
    if saved is not None and saved != asdict(config):
        raise ValueError("Campaign paper configuration changed")
    store.set_setting("campaign_paper_config", asdict(config))
    version = 2
    if store.setting("campaign_paper_version") != version:
        old = store.setting("campaign_paper_checkpoint")
        if old is not None:
            store.set_setting("campaign_paper_previous_checkpoint", old)
            store.set_setting("campaign_paper_previous_summary", store.setting("campaign_paper"))
        store.set_setting("campaign_paper_checkpoints", {})
        store.set_setting("campaign_paper_version", version)
    variants = {"baseline": config, "score_060": replace(config, min_score=.60),
                "score_075": replace(config, min_score=.75),
                "score_060_drawdown": replace(config, min_score=.60, controller="drawdown")}
    store.ensure_time_index()
    while True:
        checkpoints = store.setting("campaign_paper_checkpoints", {})
        after = min((v["watermark"] for v in checkpoints.values()), default=started-0.000001)
        now = time.time()
        rows, outcomes = store.load_window(after, now)
        times = store.resolution_times()
        updated, summaries = {}, {}
        for name, variant in variants.items():
            result = Simulator(variant).run(rows, outcomes, as_of=now, resolution_times=times,
                                            checkpoint=checkpoints.get(name), save_checkpoint=True)
            updated[name] = result.pop("checkpoint")
            summary = {k: result[k] for k in ("starting", "ending", "cash", "net_profit", "trades",
                       "hedge_completion_rate", "max_drawdown_settled", "profit_by_coin", "controller")}
            summary.update(updated=now, open_positions=len(result["open_positions"]),
                           realized_pnl=sum(t["pnl"] for t in result["trade_details"]))
            summaries[name] = summary
        with store.db:
            import json
            for key, value in (("campaign_paper_checkpoints", updated), ("campaign_paper", summaries["baseline"]),
                               ("campaign_paper_comparison", summaries)):
                store.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value, allow_nan=False)))
        if once:
            return
        await asyncio.sleep(30)


async def run(store, days, reference=None):
    started = store.setting("campaign_started")
    if started is None:
        started = time.time()
        store.set_setting("campaign_started", started)
        store.set_setting("campaign_deadline", started+days*86400)
    deadline = store.setting("campaign_deadline")
    task = asyncio.create_task(stream(store, 2, COINS))
    reference_task = asyncio.create_task(feed(store, reference, COINS)) if reference else None
    opening_task = asyncio.create_task(binance_openings(store, COINS)) if reference == "binance" else None
    paper_task = asyncio.create_task(paper_worker(store, started))
    last = store.setting("campaign_heartbeat")
    stopped = store.setting("campaign_stopped_at")
    if stopped or (last and time.time()-last > 90):
        gaps = store.setting("campaign_gaps", [])
        gaps.append([stopped or last, time.time()])
        store.set_setting("campaign_gaps", gaps)
        store.set_setting("campaign_stopped_at", None)
    try:
        while time.time() < deadline and not store.setting("campaign_stop", False):
            if task.done():
                task.result()
                raise RuntimeError("Market stream stopped unexpectedly")
            if reference_task is not None and reference_task.done():
                reference_task.result()
                raise RuntimeError("Reference feed stopped unexpectedly")
            if paper_task.done():
                paper_task.result()
                raise RuntimeError("Paper worker stopped unexpectedly")
            if opening_task is not None and opening_task.done():
                opening_task.result()
                raise RuntimeError("Opening feed stopped unexpectedly")
            store.set_setting("campaign_heartbeat", time.time())
            await asyncio.sleep(min(30, max(0, deadline-time.time())))
    finally:
        task.cancel()
        if opening_task is not None:
            opening_task.cancel()
            try:
                await opening_task
            except asyncio.CancelledError:
                pass
        paper_task.cancel()
        try:
            await paper_task
        except asyncio.CancelledError:
            pass
        if reference_task is not None:
            reference_task.cancel()
            try:
                await reference_task
            except asyncio.CancelledError:
                pass
        try:
            await task
        except asyncio.CancelledError:
            pass
    if time.time() >= deadline:
        store.set_setting("campaign_status", "reconciling")
        # Allow the last observed interval to expire and settle.
        until = deadline+1200
        while time.time() < until:
            await resolve_pending(store)
            if not store.db.execute("SELECT count(*) FROM markets WHERE outcome IS NULL").fetchone()[0]:
                break
            await asyncio.sleep(30)
        await paper_worker(store, started, once=True)
        pending = store.db.execute("SELECT count(*) FROM markets WHERE outcome IS NULL").fetchone()[0]
        store.set_setting("campaign_status", "finished_with_pending" if pending else "finished")
    else:
        store.set_setting("campaign_status", "stopped")
        store.set_setting("campaign_stopped_at", time.time())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/validation-30d.sqlite")
    p.add_argument("--days", type=float, default=30)
    p.add_argument("--reference", choices=("binance", "chainlink"))
    p.add_argument("--status", action="store_true")
    p.add_argument("--audit", action="store_true")
    p.add_argument("--stop", action="store_true")
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()
    if args.days <= 0:
        p.error("days must be positive")
    store = Store(args.db)
    try:
        if args.audit:
            import json
            db = store.db
            now = time.time()
            start = store.setting("campaign_started", now)
            print(json.dumps({
                "as_of": now, "started": start,
                "by_coin": [dict(zip(("coin","snapshots","markets","reference_snapshots"), r))
                    for r in db.execute("""SELECT json_extract(payload,'$.coin'), count(*),
                        count(DISTINCT market), sum(json_extract(payload,'$.underlying') IS NOT NULL)
                        FROM snapshots GROUP BY 1""")],
                "internal_gaps_over_10_seconds": db.execute("""SELECT count(*) FROM (
                    SELECT ts, lag(ts) OVER (PARTITION BY market ORDER BY ts) AS previous FROM snapshots)
                    WHERE ts-previous > 10""").fetchone()[0],
                "resolved_markets": db.execute("SELECT count(*) FROM markets WHERE outcome IS NOT NULL").fetchone()[0],
                "process_gaps": store.setting("campaign_gaps", []),
                "heartbeat_age_seconds": now-(store.setting("campaign_heartbeat", start)),
            }, indent=2))
            return
        if args.status:
            for key in ("campaign_started", "campaign_deadline", "campaign_heartbeat", "campaign_status", "campaign_gaps"):
                print(key, store.setting(key))
            print("snapshots", store.db.execute("SELECT count(*) FROM snapshots").fetchone()[0])
            print("resolved", store.db.execute("SELECT count(*) FROM markets WHERE outcome IS NOT NULL").fetchone()[0])
            print("paper", store.setting("campaign_paper"))
            print("comparison", store.setting("campaign_paper_comparison"))
            return
        if args.stop:
            store.set_setting("campaign_stop", True)
            return
        if args.resume:
            store.set_setting("campaign_stop", False)
            store.set_setting("campaign_status", "running")
        log_path = Path(args.db).with_suffix(".log")
        handler = RotatingFileHandler(log_path, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
        logging.basicConfig(level=logging.WARNING, handlers=[handler])
        store.set_setting("campaign_status", "running")
        asyncio.run(run(store, args.days, args.reference))
    finally:
        store.close()


if __name__ == "__main__":
    main()

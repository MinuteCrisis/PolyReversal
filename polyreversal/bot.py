"""Run the local, restartable paper bot and public market collector."""
import argparse
import asyncio
import hashlib
import json
import logging
import os
import time
from dataclasses import asdict, replace
from pathlib import Path

from .collector import COINS
from .feeds import binance_openings, feed
from .simulator import Config, Simulator
from .store import Store
from .stream import stream
from .build import fingerprint

log = logging.getLogger(__name__)
VERSION = 3
BOT_BUILD = fingerprint()


def variants(config, sequence=None, research_shadows=False):
    result = {"baseline": config,
            "higher_entry": replace(config, entry=.30, pair_target=.90),
            "drawdown_control": replace(config, controller="drawdown"),
            "adaptive_allocation": replace(config, allocation_mode="adaptive")}
    if sequence is not None:
        result["sequence_shadow"] = config
    if research_shadows:
        result.update({
            "score_60_shadow": replace(config, min_score=.60),
            "score_75_shadow": replace(config, min_score=.75),
            "sell_exit_shadow": replace(config, exit_policy="sell"),
            "hedge_exit_shadow": replace(config, exit_policy="hedge"),
            "ev_gate_shadow": replace(config, entry_filter="ev"),
        })
    return result


def advance(store, config, now, sequence=None, research_shadows=False):
    """Advance all portfolios atomically from the same observed books."""
    policies = variants(config, sequence, research_shadows)
    settings = {k: asdict(v) for k,v in policies.items()}
    if sequence is not None:
        settings["sequence_sha256"] = hashlib.sha256(
            json.dumps(sequence, sort_keys=True).encode()).hexdigest()
    saved = store.setting("bot_settings")
    if saved:
        # Older runs used the same defaults before allocation controls existed.
        saved = {**saved, "variants": {k: (asdict(Config(**v)) if isinstance(v, dict) else v)
                                      for k,v in saved.get("variants", {}).items()}}
    adding_sequence = False
    adding_allocation = False
    adding_research = False
    rebuilding = False
    if saved is not None and saved != {"version": VERSION, "variants": settings}:
        previous = saved.get("variants", {})
        rebuilding = saved.get("version") in (1, 2) and previous == settings
        unchanged = all(settings.get(k) == v for k,v in previous.items())
        adding_sequence = (saved.get("version") in (1, 2, VERSION) and sequence is not None and unchanged
                           and "sequence_shadow" not in previous
                           and set(settings)-set(previous) == {"sequence_shadow", "sequence_sha256"})
        adding_allocation = (saved.get("version") == VERSION and unchanged
                             and set(settings)-set(previous) == {"adaptive_allocation"})
        research_names = {"score_60_shadow", "score_75_shadow", "sell_exit_shadow",
                          "hedge_exit_shadow", "ev_gate_shadow"}
        adding_research = (saved.get("version") == VERSION and unchanged and research_shadows
                           and bool(set(settings)-set(previous))
                           and set(settings)-set(previous) <= research_names)
        if not adding_sequence and not adding_allocation and not adding_research and not rebuilding:
            raise ValueError("Bot configuration changed. Use a new database for a new run.")
    checkpoints = store.setting("bot_checkpoints", {})
    if rebuilding:
        # Retain the old accounting for audit and replay with the corrected wait limit.
        store.set_setting("bot_previous_version_archive", {"version": saved.get("version"),
                          "checkpoints": checkpoints,
                          "report": store.setting("bot_report")})
        checkpoints = {}
    started = store.setting("bot_started", now)
    after = min((c["watermark"] for c in checkpoints.values()), default=started-0.000001)
    if adding_sequence or adding_allocation or adding_research:
        after = min(after, started-0.000001)
    rows, outcomes = store.load_window(after, now)
    times = store.resolution_times()
    results, updated, journal = {}, {}, []
    for name, c in policies.items():
        result = Simulator(c, sequence=sequence if name == "sequence_shadow" else None).run(
                                  rows, outcomes, as_of=now, resolution_times=times,
                                  checkpoint=checkpoints.get(name), save_checkpoint=True)
        updated[name] = result.pop("checkpoint")
        results[name] = result
        timelines = [(t["market"], t["timeline"]) for t in result["trade_details"]]
        timelines += [(p["market"], p["timeline"]) for p in result["open_positions"]]
        journal.extend((name, market, t["ts"], t["state"])
                       for market, timeline in timelines for t in timeline)
    summary = {"mode": "PAPER", "started": started, "updated": now, "models": results}
    with store.db:
        store.db.execute("""CREATE TABLE IF NOT EXISTS bot_events_v3 (
            variant TEXT, market TEXT, ts REAL, state TEXT, PRIMARY KEY(variant,market,ts,state))""")
        store.db.executemany("INSERT OR IGNORE INTO bot_events_v3 VALUES (?,?,?,?)", journal)
        for key, value in (("bot_settings", {"version": VERSION, "variants": settings}),
                           ("bot_build_hash", BOT_BUILD),
                           ("bot_started", started), ("bot_checkpoints", updated),
                           ("bot_report", summary), ("paper_report", {**results["baseline"],
                            "updated": now, "mode": "PAPER"}), ("bot_heartbeat", now)):
            store.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",
                             (key, json.dumps(value, allow_nan=False)))
    return summary


def acquire_lease(store, now):
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        heartbeat = store.setting("bot_heartbeat", 0)
        if store.setting("bot_status") == "running" and now-heartbeat < 60:
            raise RuntimeError("A bot is already running against this database")
        store.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", ("bot_status", json.dumps("running")))
        store.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", ("bot_heartbeat", json.dumps(now)))


async def run(store, config, interval=10, reference=None, external_feed=False, sequence=None,
              research_shadows=False):
    acquire_lease(store, time.time())
    tasks = [] if external_feed else [asyncio.create_task(stream(store, 2, COINS))]
    if reference:
        tasks.append(asyncio.create_task(feed(store, reference, COINS)))
        if reference == "binance":
            tasks.append(asyncio.create_task(binance_openings(store, COINS)))
    store.ensure_time_index()
    try:
        while not store.setting("stop", False):
            for task in tasks:
                if task.done():
                    task.result()
                    raise RuntimeError("A market-data task stopped")
            now = time.time()
            advance(store, config, now, sequence, research_shadows)
            last = store.db.execute("SELECT max(ts) FROM snapshots").fetchone()[0]
            store.set_setting("bot_feed_age", now-last if last is not None else None)
            await asyncio.sleep(interval)
        store.set_setting("bot_status", "stopped")
    except BaseException:
        store.set_setting("bot_status", "interrupted")
        raise
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/bot-paper.sqlite")
    p.add_argument("--config")
    p.add_argument("--interval", type=float, default=10)
    p.add_argument("--reference", choices=("binance", "chainlink"))
    p.add_argument("--sequence", help="Frozen research-shadow sequence artifact")
    p.add_argument("--research-shadows", action="store_true",
                   help="Compare heuristic entry gates and alternative exits in separate paper portfolios")
    p.add_argument("--external-feed", action="store_true", help="Use an existing collector in this database")
    p.add_argument("--status", action="store_true")
    p.add_argument("--stop", action="store_true")
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()
    if args.interval < 1:
        p.error("Interval must be at least one second")
    config = Config(**json.loads(Path(args.config).read_text(encoding="utf-8"))) if args.config else Config()
    store = Store(args.db)
    try:
        if args.status:
            print(json.dumps({"status": store.setting("bot_status"),
                              "heartbeat": store.setting("bot_heartbeat"),
                              "report": store.setting("bot_report")}, indent=2))
        elif args.stop:
            store.set_setting("stop", True)
        else:
            if args.resume:
                store.set_setting("stop", False)
            logging.basicConfig(level=logging.INFO)
            if args.external_feed and args.reference:
                p.error("Reference feeds must be managed by the external collector")
            sequence = json.loads(Path(args.sequence).read_text(encoding="utf-8")) if args.sequence else None
            asyncio.run(run(store, config, args.interval, args.reference, args.external_feed, sequence,
                            args.research_shadows))
    finally:
        store.close()


if __name__ == "__main__":
    main()

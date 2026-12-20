"""Continuous paper replay of selected local archives. Sources are opened read-only."""
import argparse
import hashlib
import heapq
import json
import math
import sqlite3
from collections import Counter
from contextlib import ExitStack, closing
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from .experimental_prearmed_risk import ExperimentalPrearmedRisk, LossSizedPrearmedRisk
from .models import Snapshot
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .simulator import Config

DEFAULT = ("historical-polyorderbooks-15m.sqlite", "historical-gensx.sqlite", "historical-marketlens.sqlite")
SCENARIOS = {"base": {}, "conservative": {"latency": 3, "execution_depth": .5, "execution_slippage": .01}}
FACTORIES = {"prearmed": PrearmedHedgeSimulator, "experimental_risk": ExperimentalPrearmedRisk,
             "loss_sized": LossSizedPrearmedRisk}


def open_source(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)


def inventory(db):
    rows = db.execute("SELECT id,payload,outcome,resolved_at FROM markets WHERE outcome IN ('UP','DOWN') AND resolved_at IS NOT NULL")
    return [(mid, json.loads(payload), outcome, resolved) for mid, payload, outcome, resolved in rows]


def select_markets(inventories):
    """Prefer the first source for the same coin and interval. Reject conflicting outcomes."""
    chosen, conflicts = {}, set()
    for i, rows in enumerate(inventories):
        for mid, meta, outcome, resolved in rows:
            start, end, coin = meta.get("start"), meta.get("end"), meta.get("coin")
            if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or end-start != 900 or not coin:
                continue
            key = (coin, start)
            if key in chosen:
                if chosen[key][2] != outcome:
                    conflicts.add(key)
            else:
                chosen[key] = (i, mid, outcome, resolved, start, end)
    return [v for k, v in chosen.items() if k not in conflicts], len(conflicts)


def stream(db, ids, source_index, after=-1.0):
    # A single ordered scan permits bounded memory even for unindexed timestamps.
    db.execute("CREATE TEMP TABLE selected(id TEXT PRIMARY KEY)")
    db.executemany("INSERT INTO selected VALUES (?)", ((x,) for x in ids))
    cursor = db.execute("SELECT s.ts,s.market,s.payload FROM snapshots s JOIN selected m ON m.id=s.market WHERE s.ts>? ORDER BY s.ts,s.market", (after,))
    for ts, market, payload in cursor:
        yield ts, market, source_index, payload


def run(paths, policies=("prearmed", "experimental_risk"), scenarios=("base", "conservative"),
        payoff_artifact=None, checkpoint_path=None, resume=False):
    policy = None
    artifact_config = None
    artifact_cutoff = None
    if "payoff" in policies:
        if not payoff_artifact:
            raise ValueError("Payoff replay requires a frozen artifact")
        artifact = json.loads(Path(payoff_artifact).read_text(encoding="utf-8-sig"))
        if artifact.get("mode") != "paper_only":
            raise ValueError("Expected paper-only payoff artifact")
        artifact_config = Config(**artifact["config"])
        artifact_cutoff = artifact["cutoff"]
        policy = {"model": artifact["model"], "threshold": artifact["threshold"]}
    signature_data = {
        "sources": [(str(Path(p).resolve()), Path(p).stat().st_size, Path(p).stat().st_mtime_ns) for p in paths],
        "policies": list(policies), "scenarios": list(scenarios),
        "artifact": hashlib.sha256(Path(payoff_artifact).read_bytes()).hexdigest() if payoff_artifact else None,
        "implementation": [(p.name, hashlib.sha256(p.read_bytes()).hexdigest())
                           for p in sorted(Path(__file__).parent.glob("*.py"))],
    }
    signature = hashlib.sha256(json.dumps(signature_data, sort_keys=True).encode()).hexdigest()
    saved = None
    if resume:
        if not checkpoint_path:
            raise ValueError("Resume requires a checkpoint path")
        saved = json.loads(Path(checkpoint_path).read_text(encoding="utf-8"))
        if saved["signature"] != signature:
            raise ValueError("Checkpoint sources or implementation changed")
    elif checkpoint_path and Path(checkpoint_path).exists():
        raise FileExistsError("Checkpoint exists. Use --resume or choose a new path.")
    with ExitStack() as stack:
        dbs = [stack.enter_context(closing(open_source(p))) for p in paths]
        selected, conflicts = select_markets([inventory(db) for db in dbs])
        if not selected:
            return {"status": "no_eligible_markets"}
        outcomes = {m: o for _, m, o, _, _, _ in selected}
        times = {m: t for _, m, _, t, _, _ in selected}
        ids = [set() for _ in paths]
        for i, mid, *_ in selected:
            ids[i].add(mid)
        after = saved["watermark"] if saved else -1.0
        streams = [stream(db, ids[i], i, after) for i, db in enumerate(dbs)]
        events = heapq.merge(*streams, key=lambda x: x[:3])
        configs = {(p, s): replace(artifact_config, **SCENARIOS[s]) if p == "payoff"
                   else Config(**SCENARIOS[s]) for p in policies for s in scenarios}
        def simulator(key):
            if key[0] == "payoff":
                from .delayed_merge_research import DelayedMergeSimulator
                return DelayedMergeSimulator(configs[key], payoff_policy=policy)
            return FACTORIES[key[0]](configs[key])
        checkpoints, results = {}, {}
        observed, signals, counts, days = set(), set(), Counter(), set()
        if saved:
            checkpoints = {tuple(k.split("/")): v for k, v in saved["portfolios"].items()}
            observed, signals = set(saved["observed"]), set(saved["signals"])
            counts, days = Counter(saved["counts"]), set(saved["days"])
        start, end = min(x[4] for x in selected), max(x[5] for x in selected)
        for hour, group in groupby(events, key=lambda e: math.floor(e[0]/3600)):
            rows = []
            for ts, market, _, payload in group:
                try:
                    s = Snapshot.parse(json.loads(payload))
                    if s.market != market or s.ts != ts:
                        raise ValueError("Snapshot identity or timestamp mismatch")
                except (ValueError, KeyError, TypeError):
                    counts["invalid_snapshots"] += 1
                    continue
                rows.append(s)
                observed.add(market)
                days.add(int(ts//86400))
                counts["snapshots"] += 1
                if s.end-ts >= Config().min_remaining and any(
                        s.book(side).asks and s.book(side).asks[0].price <= Config().entry
                        for side in ("UP", "DOWN")):
                    signals.add(market)
            boundary = math.nextafter((hour+1)*3600.0, -math.inf)
            for key, config in configs.items():
                result = simulator(key).run(rows, outcomes, as_of=boundary,
                    resolution_times=times, checkpoint=checkpoints.get(key), save_checkpoint=True)
                checkpoints[key] = result["checkpoint"]
            if checkpoint_path:
                target = Path(checkpoint_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix(target.suffix+".tmp")
                state = {"signature": signature, "watermark": boundary,
                         "portfolios": {"/".join(k): v for k, v in checkpoints.items()},
                         "observed": sorted(observed), "signals": sorted(signals),
                         "counts": dict(counts), "days": sorted(days)}
                temporary.write_text(json.dumps(state, allow_nan=False), encoding="utf-8")
                temporary.replace(target)
        if not observed:
            return {"status": "no_valid_snapshots", "counts": counts}
        observed_intervals = [x for x in selected if x[1] in observed]
        start, end = min(x[4] for x in observed_intervals), max(x[5] for x in observed_intervals)
        finish = max(end+max(c.settlement_delay for c in configs.values()), max(times[m] for m in observed))+1
        for key, config in configs.items():
            result = simulator(key).run([], outcomes, as_of=finish,
                resolution_times=times, checkpoint=checkpoints.get(key), save_checkpoint=True)
            from .historical_metrics import summarize
            results["/".join(key)] = summarize(result, start, finish)
        return {"status": "evaluated", "sources": [str(p) for p in paths], "start": start, "end": end,
                "payoff_artifact_cutoff": artifact_cutoff,
                "payoff_is_independent": (start >= artifact_cutoff) if artifact_cutoff is not None else None,
                "selected_markets": len(selected), "observed_markets": len(observed),
                "conflicting_intervals_excluded": conflicts, "eligible_quote_markets": len(signals),
                "counts": dict(counts), "observed_utc_days": len(days), "portfolios": results,
                "warning": "Continuous paper balances; stored timestamps and resolution delays are used. "
                "Daily metrics include calendar gaps and settlement delays. Observed days may be partial. Quote signals are not fills. "
                "Payoff results before its training cutoff are retrospective and cannot establish independent performance. "
                "Equity-scaled exposure can fall below venue minimum size after losses, permanently blocking entries."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", nargs="+", default=[str(Path("data")/n) for n in DEFAULT])
    p.add_argument("--policies", nargs="+", choices=(*FACTORIES, "payoff"), default=list(FACTORIES))
    p.add_argument("--scenarios", nargs="+", choices=SCENARIOS, default=list(SCENARIOS))
    p.add_argument("--payoff-artifact", help="Frozen paper-only payoff JSON; uses recorded config with scenario overrides")
    p.add_argument("--output", default="reports/continuous-historical.json")
    p.add_argument("--checkpoint", help="Optional resumable local JSON checkpoint")
    p.add_argument("--resume", action="store_true")
    a = p.parse_args()
    result = run(a.db, a.policies, a.scenarios, a.payoff_artifact, a.checkpoint, a.resume)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"status": result["status"], "output": str(out)}))


if __name__ == "__main__":
    main()

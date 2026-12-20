"""Freeze a paper policy and assess a fixed future validation window."""
import argparse
import hashlib
import json
import random
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

from .build import fingerprint
from .collector import COINS
from .models import Snapshot
from .simulator import Config, Simulator

DAY = 86400


def read_state(db):
    keys = ("bot_settings", "bot_build_hash", "bot_report", "bot_status", "bot_heartbeat")
    return {k: json.loads(v) for k, v in db.execute(
        "SELECT key,value FROM settings WHERE key IN (?,?,?,?,?)", keys)}


def policy_hash(state, name):
    variants = state["bot_settings"]["variants"]
    value = {"build": state["bot_build_hash"], "policy": variants[name],
             "baseline": variants["baseline"], "sequence": variants.get("sequence_sha256")}
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def verify_runtime(state, now):
    if state.get("bot_status") != "running" or now-state.get("bot_heartbeat", 0) > 120:
        raise ValueError("A fresh running paper bot is required")
    if state.get("bot_build_hash") != fingerprint():
        raise ValueError("Running bot build differs from the current source. Restart it first.")


def freeze(db, name, now, days=30, sequence=None):
    if days < 30:
        raise ValueError("Validation requires at least 30 full UTC days")
    state = read_state(db)
    verify_runtime(state, now)
    if name not in state["bot_settings"]["variants"] or name == "sequence_sha256":
        raise ValueError("Unknown paper policy")
    if name == "sequence_shadow":
        if sequence is None or hashlib.sha256(json.dumps(sequence, sort_keys=True).encode()).hexdigest() != (
                state["bot_settings"]["variants"].get("sequence_sha256")):
            raise ValueError("Supply the matching frozen sequence artifact")
    run_started = state["bot_report"]["started"]
    start = (int(now)//DAY+1)*DAY
    return {"policy": name, "frozen_at": now, "start": start, "end": start+days*DAY,
            "days": days, "hash": policy_hash(state, name), "build": state["bot_build_hash"],
            "run_started": run_started, "mode": "fresh_25_forward_replay",
            "sequence": sequence if name == "sequence_shadow" else None}


def coverage(db, start, end, hold=6, coins=COINS):
    """Union of observed book intervals, capped at hold seconds and market expiry."""
    if hold <= 0 or end < start:
        raise ValueError("Invalid coverage window")
    seconds = defaultdict(float)
    last_end = defaultdict(lambda: start)
    rows = db.execute("""SELECT s.ts,json_extract(m.payload,'$.coin'),
        json_extract(m.payload,'$.end') FROM snapshots s JOIN markets m ON m.id=s.market
        WHERE s.ts>=? AND s.ts<? ORDER BY s.ts""", (start, end))
    for ts, coin, expiry in rows:
        if coin not in coins or expiry is None:
            continue
        a = max(ts, last_end[coin], start)
        b = min(ts+hold, expiry, end)
        if b <= a:
            continue
        last_end[coin] = b
        while a < b:
            day = int(a//DAY)
            until = min(b, (day+1)*DAY)
            seconds[(day, coin)] += until-a
            a = until
    return {str(day): {coin: seconds[(day, coin)]/DAY for coin in coins}
            for day in range(int(start//DAY), int(end//DAY))}


def confidence(values, block=3, iterations=3000, seed=23):
    """Moving-block bootstrap of mean daily P&L."""
    if len(values) < 2*block:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(iterations):
        sample = []
        while len(sample) < n:
            i = rng.randrange(n-block+1)
            sample.extend(values[i:i+block])
        means.append(sum(sample[:n])/n)
    means.sort()
    return [means[int(.025*(iterations-1))], means[int(.975*(iterations-1))]]


def attributed(report, name, start, end):
    model = report["models"][name]
    daily = defaultdict(float)
    count = pending = invalid = 0
    for trade in model["trade_details"]:
        timeline = trade.get("timeline", [])
        if not timeline or timeline[-1].get("state") != "COMPLETED":
            invalid += 1
            continue
        entered = timeline[0]["ts"]
        if start <= entered < end:
            daily[int(entered//DAY)] += trade["pnl"]
            count += 1
    for position in model["open_positions"]:
        timeline = position.get("timeline", [])
        if not timeline:
            invalid += 1
        elif start <= timeline[0]["ts"] < end:
            pending += 1
    return daily, count, pending, invalid


def replay_window(db, state, name, manifest, now):
    """Replay the fixed future window from fresh capital in bounded hourly chunks."""
    start, end = manifest["start"], manifest["end"]
    variants = state["bot_settings"]["variants"]
    outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?",
                               (now,)))
    times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL AND resolved_at<=?",
                            (now,)))
    policies = {"baseline": None}
    policies[name] = manifest.get("sequence") if name == "sequence_shadow" else None
    if name == "sequence_shadow":
        sequence = policies[name]
        digest = hashlib.sha256(json.dumps(sequence, sort_keys=True).encode()).hexdigest()
        if digest != variants.get("sequence_sha256"):
            raise ValueError("Frozen sequence artifact differs from the running policy")
    configs = {k: Config(**variants[k]) for k in policies}
    if any(c.balance != 25 for c in configs.values()):
        raise ValueError("Forward validation requires $25 starting capital")
    checkpoints, models = {}, {}
    cursor = start-0.000001
    while cursor < end:
        boundary = min(end, cursor+3600)
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts>? AND ts<=? ORDER BY ts,market",
            (cursor, boundary if boundary < end else end-0.000001))]
        for policy, sequence in policies.items():
            result = Simulator(configs[policy], sequence=sequence).run(
                rows, outcomes, as_of=boundary, resolution_times=times,
                checkpoint=checkpoints.get(policy), save_checkpoint=True)
            checkpoints[policy] = result.pop("checkpoint")
            models[policy] = result
        cursor = boundary
    # Allow all positions opened in the window to settle using known outcomes.
    for policy, sequence in policies.items():
        result = Simulator(configs[policy], sequence=sequence).run(
            [], outcomes, as_of=now, resolution_times=times, checkpoint=checkpoints[policy])
        models[policy] = result
    return {"models": models}


def evaluate(db, manifest, now):
    state = read_state(db)
    verify_runtime(state, now)
    name = manifest["policy"]
    if (manifest.get("mode") != "fresh_25_forward_replay" or
            manifest.get("run_started") != state["bot_report"]["started"] or
            name not in state["bot_settings"]["variants"] or
            manifest["hash"] != policy_hash(state, name) or manifest["build"] != state["bot_build_hash"]):
        return {"status": "invalidated", "reason": "Policy or implementation changed"}
    start, end = manifest["start"], manifest["end"]
    report = state["bot_report"]
    observed_end = min(end, int(min(now, report["updated"]))//DAY*DAY)
    if observed_end < end:
        return {"status": "collecting", "complete_days": max(0, int((observed_end-start)//DAY)),
                "required_days": manifest["days"],
                "statistical_gate_passed": False}
    report = replay_window(db, state, name, manifest, now)
    cov = coverage(db, start, observed_end)
    days = list(range(int(start//DAY), int(observed_end//DAY)))
    candidate, n, pending, invalid = attributed(report, name, start, observed_end)
    baseline, bn, bp, bi = attributed(report, "baseline", start, observed_end)
    values = [candidate[d] for d in days]
    difference = [candidate[d]-baseline[d] for d in days]
    low = [d for d in days if min(cov[str(d)].values()) < .80
           or sum(cov[str(d)].values())/len(COINS) < .90]
    ci, delta_ci = confidence(values), confidence(difference)
    complete = observed_end == end
    passed = (complete and not low and not (pending or bp or invalid or bi) and n > 0
              and ci is not None and ci[0] > 0
              and (name == "baseline" or (delta_ci is not None and delta_ci[0] > 0)))
    mean = sum(values)/len(values)
    return {"status": "window_complete" if complete else "collecting",
            "complete_days": len(days), "required_days": manifest["days"],
            "candidate_trades": n, "baseline_trades": bn, "pending": pending,
            "baseline_pending": bp, "invalid_records": invalid+bi,
            "low_coverage_days": low, "mean_daily_pnl": mean,
            "daily_target_met": mean >= 2, "mean_daily_95pct_interval": ci,
            "mean_daily_improvement_95pct_interval": delta_ci,
            "statistical_gate_passed": passed,
            "warning": "Research gate only. Coverage assumes continuous listings and a six-second "
                       "book hold. P&L is attributed to entry day after settlement. "
                       "Bootstrap intervals are approximate. Operator eligibility, execution "
                       "and operational readiness require separate verification."}


def progress(db, manifest, now):
    """Cheap status check for frequent reports. Full coverage is evaluated separately."""
    state = read_state(db)
    verify_runtime(state, now)
    name = manifest["policy"]
    if (manifest.get("mode") != "fresh_25_forward_replay" or
            manifest.get("run_started") != state["bot_report"]["started"] or
            name not in state["bot_settings"]["variants"] or
            manifest["hash"] != policy_hash(state, name)):
        return {"status": "invalidated", "policy": name}
    observed = min(now, state["bot_report"]["updated"], manifest["end"])
    days = max(0, int((int(observed)//DAY*DAY-manifest["start"])//DAY))
    return {"status": "window_complete" if observed >= manifest["end"] else "collecting",
            "policy": name, "complete_days": days, "required_days": manifest["days"],
            "window_end": manifest["end"], "statistical_gate_passed": None}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--policy", required=True)
    f.add_argument("--manifest", required=True)
    f.add_argument("--sequence", help="Frozen sequence artifact when testing sequence_shadow")
    e = sub.add_parser("evaluate")
    e.add_argument("--manifest", required=True)
    a = p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        if a.command == "freeze":
            sequence = json.loads(Path(a.sequence).read_text(encoding="utf-8")) if a.sequence else None
            result = freeze(db, a.policy, time.time(), sequence=sequence)
            path = Path(a.manifest)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as out:
                json.dump(result, out, indent=2)
        else:
            manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
            result = evaluate(db, manifest, time.time())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

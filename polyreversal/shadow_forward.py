"""Frozen forward validation for experimental paper policies."""
import argparse
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .adaptive_hedge_simulator import AdaptiveHedgeSimulator
from .daily_budget_shadow import identity
from .forward_gate import DAY, attributed, confidence, coverage
from .collector import COINS
from .models import Snapshot
from .risk_budget_simulator import BudgetSimulator
from .simulator import Config, Simulator

CANDIDATES = {
    "adaptive": (AdaptiveHedgeSimulator, "adaptive_hedge_simulator.py"),
    "budget": (BudgetSimulator, "risk_budget_simulator.py"),
}


def gate_hash():
    root = Path(__file__).parent
    h = hashlib.sha256()
    for name in ("shadow_forward.py", "forward_gate.py", "daily_budget_shadow.py"):
        h.update(name.encode()+b"\0"+(root/name).read_bytes()+b"\0")
    return h.hexdigest()


def config_from(db):
    settings = json.loads(db.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
    config = Config(**settings["variants"]["drawdown_control"])
    if config.balance != 25:
        raise ValueError("Validation requires $25 starting capital")
    return config


def freeze(db, name, now):
    config = config_from(db)
    start = (int(now)//DAY+1)*DAY
    return {"candidate": name, "frozen_at": now, "start": start, "end": start+30*DAY,
            "days": 30, "signature": identity(config, CANDIDATES[name][1]), "gate_hash": gate_hash()}


def replay(db, config, candidate, start, end, now):
    outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (now,)))
    times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (now,)))
    factories = {"control": Simulator, "candidate": CANDIDATES[candidate][0]}
    checkpoints, models = {}, {}
    cursor = start-0.000001
    while cursor < end:
        boundary = min(end, cursor+3600)
        through = boundary if boundary < end else end-0.000001
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts>? AND ts<=? ORDER BY ts,market", (cursor, through))]
        for name, factory in factories.items():
            result = factory(config).run(rows, outcomes, as_of=boundary, resolution_times=times,
                checkpoint=checkpoints.get(name), save_checkpoint=True)
            checkpoints[name] = result.pop("checkpoint")
        cursor = boundary
    for name, factory in factories.items():
        models[name] = factory(config).run([], outcomes, as_of=now, resolution_times=times,
                                           checkpoint=checkpoints[name])
    return {"models": models}


def evaluate(db, manifest, now):
    name = manifest["candidate"]
    config = config_from(db)
    if (name not in CANDIDATES or manifest["days"] < 30
            or manifest["end"]-manifest["start"] != manifest["days"]*DAY
            or manifest["start"] % DAY or manifest["start"] <= manifest["frozen_at"]
            or manifest.get("gate_hash") != gate_hash()
            or manifest["signature"] != identity(config, CANDIDATES[name][1])):
        return {"status": "invalidated", "statistical_gate_passed": False}
    start, end = manifest["start"], manifest["end"]
    complete = max(0, int((min(now, end)//DAY*DAY-start)//DAY))
    if now < end:
        return {"status": "collecting", "complete_days": complete,
                "required_days": manifest["days"], "statistical_gate_passed": False}
    models = replay(db, config, name, start, end, now)
    cov = coverage(db, start, end)
    days = list(range(start//DAY, end//DAY))
    low = [d for d in days if min(cov[str(d)].values()) < .80
           or sum(cov[str(d)].values())/len(COINS) < .90]
    candidate, n, pending, invalid = attributed(models, "candidate", start, end)
    control, cn, cp, ci = attributed(models, "control", start, end)
    values = [candidate[d] for d in days]
    delta = [candidate[d]-control[d] for d in days]
    ci_pnl, ci_delta = confidence(values), confidence(delta)
    passed = (not low and not (pending or cp or invalid or ci) and n > 0
              and ci_pnl[0] > 0 and ci_delta[0] > 0)
    mean = sum(values)/len(days)
    return {"status": "window_complete", "complete_days": len(days), "candidate_trades": n,
            "control_trades": cn, "pending": pending+cp, "invalid": invalid+ci,
            "low_coverage_days": low, "mean_daily_pnl": mean, "daily_target_met": mean >= 2,
            "mean_daily_95pct_interval": ci_pnl, "improvement_95pct_interval": ci_delta,
            "statistical_gate_passed": passed,
            "warning": "Simulated fills and approximate block bootstrap. Operator eligibility "
                       "and operational readiness require separate verification."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=("freeze", "evaluate"))
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--candidate", choices=CANDIDATES, default="adaptive")
    p.add_argument("--manifest", required=True)
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if a.command == "freeze":
            result = freeze(db, a.candidate, time.time())
            with Path(a.manifest).open("x", encoding="utf-8") as f:
                json.dump(result, f, indent=2)
        else:
            result = evaluate(db, json.loads(Path(a.manifest).read_text(encoding="utf-8")), time.time())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Supplement frozen shadow validation with execution stress and strict coverage."""
import argparse
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from . import prearmed_forward, prearmed_budget_forward, prearmed_sell_stop_forward
from . import shadow_forward as base
from .forward_gate import DAY, attributed, confidence
from .models import Snapshot
from .shadow_stress import execute
from .strict_coverage import measure
from .simulator import Simulator

SCENARIOS = {
    "conservative": {"latency": 3, "execution_depth": .5, "execution_slippage": .01},
    "fee_queue_proxy": {"latency": 5, "execution_depth": .4, "execution_slippage": .01},
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def implementation():
    root = Path(__file__).parent
    files = ("forward_stress_gate.py", "shadow_stress.py", "strict_coverage.py",
             "fee_precision_audit.py", "shadow_forward.py")
    return digest({name: hashlib.sha256((root/name).read_bytes()).hexdigest() for name in files})


def freeze(db, manifest, now):
    state = base.evaluate(db, manifest, now)
    if state["status"] != "collecting" or now >= manifest["start"]:
        raise ValueError("Freeze the supplemental checks before the validation window")
    return {"base_manifest": manifest, "base_digest": digest(manifest),
            "implementation": implementation(), "frozen_at": now}


def summarize(models, start, end):
    days = list(range(int(start//DAY), int(end//DAY)))
    candidate, n, pending, invalid = attributed(models, "candidate", start, end)
    control, cn, cp, ci = attributed(models, "control", start, end)
    values = [candidate[d] for d in days]
    delta = [candidate[d]-control[d] for d in days]
    pnl_ci, delta_ci = confidence(values), confidence(delta)
    passed = (n > 0 and not (pending or cp or invalid or ci) and pnl_ci is not None
              and delta_ci is not None and pnl_ci[0] > 0 and delta_ci[0] > 0)
    return {"passed": passed, "candidate_trades": n, "control_trades": cn,
            "pending": pending+cp, "invalid": invalid+ci,
            "mean_daily_pnl": sum(values)/len(values) if values else None,
            "mean_daily_95pct_interval": pnl_ci, "improvement_95pct_interval": delta_ci}


def replay(db, manifest, now, scenario):
    config = replace(base.config_from(db), **SCENARIOS[scenario])
    start, end = manifest["start"], manifest["end"]
    outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (now,)))
    times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (now,)))
    factories = {"control": Simulator, "candidate": base.CANDIDATES[manifest["candidate"]][0]}
    checkpoints = {}
    cursor = start-0.000001
    while cursor < end:
        boundary = min(end, cursor+3600)
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots WHERE ts>? AND ts<=? ORDER BY ts,market",
            (cursor, boundary if boundary < end else end-0.000001))]
        for name, factory in factories.items():
            result = execute(factory, config, scenario, rows, outcomes, as_of=boundary,
                             resolution_times=times, checkpoint=checkpoints.get(name),
                             save_checkpoint=True)
            checkpoints[name] = result.pop("checkpoint")
        cursor = boundary
    return {"models": {name: execute(factory, config, scenario, [], outcomes, as_of=now,
                        resolution_times=times, checkpoint=checkpoints[name])
                       for name, factory in factories.items()}}


def evaluate(db, frozen, now):
    manifest = frozen["base_manifest"]
    if (frozen["base_digest"] != digest(manifest) or frozen["implementation"] != implementation()
            or frozen["frozen_at"] >= manifest["start"]):
        return {"status": "invalidated", "passed": False}
    gate = base.evaluate(db, manifest, now)
    if gate["status"] != "window_complete":
        return {"status": gate["status"], "passed": False, "base": gate}
    coverage = measure(db, manifest["start"], manifest["end"])
    stress = {name: summarize(replay(db, manifest, now, name), manifest["start"], manifest["end"])
              for name in SCENARIOS}
    passed = (gate.get("statistical_gate_passed") is True and not coverage["low_coverage_days"]
              and all(s["passed"] for s in stress.values()))
    return {"status": "window_complete", "passed": passed, "base": gate,
            "strict_coverage": coverage, "stress": stress,
            "warning": "Stress assumptions are proxies for execution. A pass cannot establish live fills."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=("freeze", "evaluate"))
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--manifest", required=True, help="Original frozen shadow manifest")
    p.add_argument("--supplement", required=True, help="Supplemental manifest")
    a = p.parse_args()
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if a.command == "freeze":
            result = freeze(db, json.loads(Path(a.manifest).read_text(encoding="utf-8")), time.time())
            with Path(a.supplement).open("x", encoding="utf-8") as out:
                json.dump(result, out, indent=2)
        else:
            result = json.loads(Path(a.supplement).read_text(encoding="utf-8"))
            if digest(json.loads(Path(a.manifest).read_text(encoding="utf-8"))) != result["base_digest"]:
                raise ValueError("Original manifest changed")
            result = evaluate(db, result, time.time())
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

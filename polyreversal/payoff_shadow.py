"""Frozen payoff policy versus prearmed baseline on new paper observations."""
import argparse
import hashlib
import json
import logging
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from .build import fingerprint
from .delayed_merge_research import DelayedMergeSimulator
from .models import Snapshot
from .payoff_gate_study import choose_threshold, fit
from .prearmed_entry_calibration import load_records
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .simulator import Config
from .supervisor import exclusive


def connect_source(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)


def source_config(db):
    settings = json.loads(db.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
    return Config(**settings["variants"]["drawdown_control"])


def signature(artifact):
    digest = hashlib.sha256(fingerprint().encode())
    for name in ("prearmed_hedge_simulator.py", "delayed_merge_research.py", "payoff_gate_study.py",
                 "prearmed_entry_calibration.py", "payoff_shadow.py"):
        digest.update(Path(__file__).with_name(name).read_bytes())
    digest.update(json.dumps(artifact, sort_keys=True, allow_nan=False).encode())
    return digest.hexdigest()


def freeze(source, artifact_path, hours=24, now=None):
    if hours <= 0:
        raise ValueError("Positive history window required")
    cutoff = (time.time() if now is None else now)-10
    with closing(connect_source(source)) as db:
        db.execute("BEGIN")
        config = source_config(db)
        records = load_records(db, cutoff, hours, config)
    periods = sorted({r["start"] for r in records})
    if len(periods) < 15:
        raise ValueError("Insufficient historical intervals to freeze a policy")
    boundary = periods[int(.8*len(periods))]
    train = [r for r in records if r["start"] < boundary and r["available"] <= boundary]
    valid = [r for r in records if r["start"] >= boundary and r["available"] <= cutoff]
    if min(len(train), len(valid)) < 5:
        raise ValueError("Insufficient settled training or validation signals")
    model = fit(train)
    artifact = {"mode": "paper_only", "cutoff": cutoff, "config": asdict(config),
                "validation_start": boundary, "train_signals": len(train), "validation_signals": len(valid),
                "model": model, "threshold": choose_threshold(model, valid)}
    path = Path(artifact_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Never silently replace a policy that may already be under evaluation.
    with path.open("x", encoding="utf-8") as f:
        json.dump(artifact, f, indent=2, allow_nan=False)
    return {k: artifact[k] for k in ("mode", "cutoff", "train_signals", "validation_signals", "threshold")}


def update(source, state_path, artifact_path, now=None):
    cutoff = (time.time() if now is None else now)-10
    state_path = Path(state_path)
    if state_path.resolve() in (Path(source).resolve(), Path(artifact_path).resolve()):
        raise ValueError("State must be separate from source and artifact")
    artifact = json.loads(Path(artifact_path).read_text(encoding="utf-8"))
    if artifact["mode"] != "paper_only" or cutoff < artifact["cutoff"]:
        raise ValueError("Invalid policy or clock before training cutoff")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_source(source)) as src, closing(sqlite3.connect(state_path, timeout=1)) as state:
        src.execute("BEGIN")
        config = source_config(src)
        if asdict(config) != artifact["config"]:
            raise ValueError("Source configuration changed; use a new evaluation")
        sig = signature(artifact)
        state.execute("CREATE TABLE IF NOT EXISTS shadow (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        state.commit()
        state.execute("BEGIN IMMEDIATE")
        saved = state.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        data = json.loads(saved[0]) if saved else {"signature": sig, "start": cutoff,
                "watermark": cutoff, "checkpoints": {}, "models": {
                    name: {"starting": config.balance, "ending": config.balance, "net_profit": 0,
                           "trades": 0, "open_positions": 0} for name in ("baseline", "payoff")}}
        if data["signature"] != sig or cutoff < data["watermark"]:
            raise ValueError("Policy changed or clock moved backwards")
        outcomes = dict(src.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (cutoff,)))
        times = dict(src.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (cutoff,)))
        policy = {"model": artifact["model"], "threshold": artifact["threshold"]}
        cursor = data["watermark"]
        while cursor < cutoff:
            boundary = min(cutoff, cursor+300)
            rows = [Snapshot.parse(json.loads(p)) for (p,) in src.execute(
                """SELECT payload FROM snapshots WHERE ts>? AND ts<=?
                AND json_extract(payload,'$.start')>=? ORDER BY ts,market""", (cursor, boundary, data["start"]))]
            for name, sim in (("baseline", PrearmedHedgeSimulator(config)),
                              ("payoff", DelayedMergeSimulator(config, payoff_policy=policy))):
                result = sim.run(rows, outcomes, as_of=boundary, resolution_times=times,
                    checkpoint=data["checkpoints"].get(name), save_checkpoint=True)
                data["checkpoints"][name] = result.pop("checkpoint")
                data["models"][name] = {k: result[k] for k in ("starting", "ending", "net_profit", "trades")}
                data["models"][name]["open_positions"] = len(result["open_positions"])
            cursor = boundary
        data["watermark"] = cutoff
        state.execute("INSERT OR REPLACE INTO shadow VALUES (1,?)", (json.dumps(data, allow_nan=False),))
        state.commit()
    return {k: data[k] for k in ("start", "watermark", "signature", "models")}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("freeze", "run"))
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--artifact", default="data/payoff-policy-v1.json")
    p.add_argument("--state", default="data/payoff-shadow-v1.sqlite")
    p.add_argument("--output", default="reports/payoff-shadow-v1.json")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--interval", type=float)
    a = p.parse_args()
    if a.action == "freeze":
        print(json.dumps(freeze(a.db, a.artifact, a.hours), indent=2))
        return
    def publish():
        result = update(a.db, a.state, a.artifact)
        path = Path(a.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix+".tmp")
        temp.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        temp.replace(path)
        return result
    if a.interval is None:
        print(json.dumps(publish(), indent=2))
        return
    if a.interval < 1:
        p.error("Interval must be positive")
    with exclusive(Path(a.state).with_suffix(".lock")):
        while True:
            try:
                publish()
            except Exception:
                logging.exception("Payoff shadow update failed")
            time.sleep(a.interval)

if __name__ == "__main__":
    main()

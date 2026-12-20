"""Persistent, read-only-source paper comparison for the daily exposure guard."""
import argparse
from contextlib import closing
import hashlib
import json
import logging
import sqlite3
import time
from dataclasses import asdict
from pathlib import Path

from .build import fingerprint
from .models import Snapshot
from .risk_budget_simulator import BudgetSimulator
from .simulator import Config, Simulator


def identity(config, candidate_file="risk_budget_simulator.py"):
    h = hashlib.sha256()
    h.update(fingerprint().encode())
    h.update(Path(__file__).with_name(candidate_file).read_bytes())
    h.update(json.dumps(asdict(config), sort_keys=True).encode())
    return h.hexdigest()


def update(source, state_path, now=None, candidate_factory=BudgetSimulator,
           candidate_file="risk_budget_simulator.py", candidate_name="guarded"):
    now = time.time() if now is None else now
    cutoff = now-10  # Allow source writes to finish before advancing the watermark.
    state_path = Path(state_path)
    if state_path.resolve() == Path(source).resolve():
        raise ValueError("Shadow state must be separate from the source database")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(state_path, timeout=1)) as state:
        src.execute("BEGIN")
        state.execute("CREATE TABLE IF NOT EXISTS shadow (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        state.commit()
        state.execute("BEGIN IMMEDIATE")
        settings = json.loads(src.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
        if config.balance != 25:
            raise ValueError("Shadow comparison requires a $25 starting balance")
        signature = identity(config, candidate_file)
        saved = state.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if saved:
            data = json.loads(saved[0])
            if data["signature"] != signature:
                raise ValueError("Shadow implementation changed; use a new state database")
        else:
            data = {"signature": signature, "start": cutoff, "watermark": cutoff,
                    "checkpoints": {}, "models": {}}
        if cutoff < data["watermark"]:
            raise ValueError("Clock moved backwards")
        outcomes = dict(src.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (cutoff,)))
        times = dict(src.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (cutoff,)))
        cursor = data["watermark"]
        while cursor < cutoff:
            boundary = min(cutoff, cursor+300)
            rows = [Snapshot.parse(json.loads(p)) for (p,) in src.execute(
                "SELECT payload FROM snapshots WHERE ts>? AND ts<=? ORDER BY ts,market",
                (cursor, boundary))]
            for name, factory in (("control", Simulator), (candidate_name, candidate_factory)):
                result = factory(config).run(rows, outcomes, as_of=boundary, resolution_times=times,
                    checkpoint=data["checkpoints"].get(name), save_checkpoint=True)
                data["checkpoints"][name] = result.pop("checkpoint")
                data["models"][name] = {k: result[k] for k in
                    ("starting", "ending", "net_profit", "trades", "max_drawdown_settled")}
                data["models"][name]["open_positions"] = len(result["open_positions"])
            cursor = boundary
        data["watermark"] = cutoff
        state.execute("INSERT OR REPLACE INTO shadow VALUES (1,?)",
                      (json.dumps(data, allow_nan=False),))
        state.commit()
        return {k: data[k] for k in ("start", "watermark", "signature", "models")}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/daily-budget-shadow.sqlite")
    p.add_argument("--output", default="reports/daily-budget-shadow.json")
    p.add_argument("--interval", type=float, help="Repeat after this many seconds")
    a = p.parse_args()
    if a.interval is not None and a.interval < 1:
        p.error("Interval must be positive")
    if a.interval is not None:
        from .supervisor import exclusive
        with exclusive(Path(a.state).with_suffix(".lock")):
            while True:
                try:
                    publish(a.db, a.state, a.output)
                except Exception:
                    logging.exception("Daily budget shadow update failed")
                time.sleep(a.interval)
    else:
        print(json.dumps(publish(a.db, a.state, a.output), indent=2))


def publish(source, state, output):
    result = update(source, state)
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix+".tmp")
    temporary.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)
    return result


if __name__ == "__main__":
    main()

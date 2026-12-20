"""Forward-only paper comparison for a single delayed entry retry."""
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
from .models import Snapshot
from .payoff_shadow import connect_source, source_config
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .retry_entry_research import RetryEntrySimulator
from .supervisor import exclusive


def signature(config, delay):
    h = hashlib.sha256(fingerprint().encode())
    for name in ("prearmed_hedge_simulator.py", "retry_entry_research.py", "retry_entry_shadow.py"):
        h.update(Path(__file__).with_name(name).read_bytes())
    h.update(json.dumps([asdict(config), delay], sort_keys=True).encode())
    return h.hexdigest()


def update(source, state_path, delay=2, now=None):
    if delay <= 0:
        raise ValueError("Positive retry delay required")
    cutoff = (time.time() if now is None else now)-10
    path = Path(state_path)
    if path.resolve() == Path(source).resolve():
        raise ValueError("State must be separate from source")
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_source(source)) as src, closing(sqlite3.connect(path, timeout=1)) as state:
        src.execute("BEGIN")
        config = source_config(src)
        sig = signature(config, delay)
        state.execute("CREATE TABLE IF NOT EXISTS shadow (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
        state.commit()
        state.execute("BEGIN IMMEDIATE")
        saved = state.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        data = json.loads(saved[0]) if saved else {"signature": sig, "start": cutoff, "watermark": cutoff,
            "checkpoints": {}, "models": {n: {"starting": config.balance, "ending": config.balance,
                "net_profit": 0, "trades": 0, "open_positions": 0} for n in ("baseline", "retry")}}
        if data["signature"] != sig or cutoff < data["watermark"]:
            raise ValueError("Policy changed or clock moved backwards")
        outcomes = dict(src.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (cutoff,)))
        times = dict(src.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (cutoff,)))
        cursor = data["watermark"]
        while cursor < cutoff:
            boundary = min(cutoff, cursor+300)
            rows = [Snapshot.parse(json.loads(p)) for (p,) in src.execute("""SELECT payload FROM snapshots
                WHERE ts>? AND ts<=? AND json_extract(payload,'$.start')>=? ORDER BY ts,market""",
                (cursor, boundary, data["start"]))]
            for name, sim in (("baseline", PrearmedHedgeSimulator(config)),
                              ("retry", RetryEntrySimulator(config, retry_delay=delay))):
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
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/retry-entry-shadow-v1.sqlite")
    p.add_argument("--output", default="reports/retry-entry-shadow-v1.json")
    p.add_argument("--interval", type=float)
    a = p.parse_args()
    def publish():
        result = update(a.db, a.state)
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
                logging.exception("Retry shadow update failed")
            time.sleep(a.interval)

if __name__ == "__main__":
    main()

"""Independent paper comparison with a persistent decision and execution journal."""
import argparse
import hashlib
import json
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .delayed_merge_research import DelayedMergeSimulator
from .models import Snapshot
from .payoff_shadow import connect_source, signature, source_config
from .predictor import features
from .payoff_gate_study import predict, selected
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .supervisor import exclusive

HORIZONS = (86400, 3*86400, 7*86400, 14*86400)


def completion_time(trade):
    return next((x["ts"] for x in reversed(trade["timeline"]) if x["state"] == "COMPLETED"), None)


def performance(db, start, watermark, horizon=None):
    end = min(watermark, start+horizon) if horizon else watermark
    models = {}
    for name in ("baseline", "payoff"):
        trades = [json.loads(r[0]) for r in db.execute(
            "SELECT payload FROM closed WHERE model=? AND ts<=? ORDER BY ts,market", (name, end))]
        pnl = [t["pnl"] for t in trades]
        equity = peak = 25.
        drawdown = 0.
        for value in pnl:
            equity += value
            peak = max(peak, equity)
            drawdown = max(drawdown, peak-equity)
        signals = db.execute("SELECT count(*) FROM signals WHERE ts<=?", (end,)).fetchone()[0]
        models[name] = {"starting": 25., "ending": equity, "net_profit": sum(pnl),
            "trades": len(pnl), "wins": sum(p > 0 for p in pnl), "eligible_signals": signals,
            "max_drawdown_settled": drawdown, "open_positions": None}
    return {"through": end, "complete": bool(horizon and watermark >= start+horizon), "models": models}


def update(source, state_path, artifact_path, now=None):
    source, state_path, artifact_path = map(Path, (source, state_path, artifact_path))
    if len({p.resolve() for p in (source, state_path, artifact_path)}) != 3:
        raise ValueError("Source, state and artifact must be distinct")
    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
    if artifact.get("mode") != "paper_only":
        raise ValueError("Paper-only artifact required")
    sig = hashlib.sha256((signature(artifact)+Path(__file__).read_text(encoding="utf-8")).encode()).hexdigest()
    cutoff = (time.time() if now is None else now)-10
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect_source(source)) as src, closing(sqlite3.connect(state_path, timeout=5)) as db:
        src.execute("BEGIN")
        config = source_config(src)
        from dataclasses import asdict
        if config.balance != 25 or asdict(config) != artifact["config"] or cutoff < artifact["cutoff"]:
            raise ValueError("Configuration changed or clock before policy cutoff")
        db.executescript("""
          CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, payload TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS signals (market TEXT PRIMARY KEY, ts REAL, payload TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, model TEXT, ts REAL, market TEXT, payload TEXT);
          CREATE TABLE IF NOT EXISTS closed (model TEXT, market TEXT, ts REAL, payload TEXT,
                                             PRIMARY KEY(model,market));
        """)
        db.execute("BEGIN IMMEDIATE")
        saved = db.execute("SELECT payload FROM state WHERE id=1").fetchone()
        data = json.loads(saved[0]) if saved else {"signature": sig, "start": cutoff,
                                                  "watermark": cutoff, "checkpoints": {}}
        if data["signature"] != sig or cutoff < data["watermark"]:
            raise ValueError("Policy changed or clock moved backwards; use a new state file")
        outcomes = dict(src.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (cutoff,)))
        times = dict(src.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (cutoff,)))
        policy = {"model": artifact["model"], "threshold": artifact["threshold"]}
        cursor = data["watermark"]
        while cursor < cutoff:
            boundary = min(cutoff, cursor+300)
            rows = [Snapshot.parse(json.loads(p)) for (p,) in src.execute(
                """SELECT payload FROM snapshots WHERE ts>? AND ts<=?
                   AND json_extract(payload,'$.start')>=? ORDER BY ts,market""",
                (cursor, boundary, data["start"]))]
            for s in rows:
                if s.end-s.ts < config.min_remaining:
                    continue
                candidates = [(s.book(k).asks[0].price, k) for k in ("UP", "DOWN")
                              if s.book(k).asks and s.book(k).asks[0].price <= config.entry]
                if not candidates or db.execute("SELECT 1 FROM signals WHERE market=?", (s.market,)).fetchone():
                    continue
                side = min(candidates)[1]
                history = [Snapshot.parse(json.loads(p)) for (p,) in src.execute(
                    "SELECT payload FROM snapshots WHERE market=? AND ts>? AND ts<=? ORDER BY ts",
                    (s.market, data["start"], s.ts))]
                values = features(history, side, config)
                estimate = predict(policy["model"], {"coin": s.coin, "features": values})
                record = {"coin": s.coin, "side": side, "features": values, "payoff_estimate": estimate,
                          "payoff_policy_accepts": selected(None, estimate, policy["threshold"])}
                db.execute("INSERT INTO signals VALUES (?,?,?)", (s.market, s.ts, json.dumps(record, allow_nan=False)))
            for name, sim in (("baseline", PrearmedHedgeSimulator(config)),
                              ("payoff", DelayedMergeSimulator(config, payoff_policy=policy))):
                result = sim.run(rows, outcomes, as_of=boundary, resolution_times=times,
                                 checkpoint=data["checkpoints"].get(name), save_checkpoint=True, audit=True)
                cp = result["checkpoint"]
                data["checkpoints"][name] = cp
                db.executemany("INSERT INTO events(model,ts,market,payload) VALUES (?,?,?,?)",
                    ((name, e["ts"], e["market"], json.dumps(e, allow_nan=False)) for e in result["execution_audit"]))
                for trade in cp["trades"]:
                    ts = completion_time(trade)
                    if ts is not None:
                        db.execute("INSERT OR IGNORE INTO closed VALUES (?,?,?,?)",
                                   (name, trade["market"], ts, json.dumps(trade, allow_nan=False)))
            cursor = boundary
        data["watermark"] = cutoff
        db.execute("INSERT OR REPLACE INTO state VALUES (1,?)", (json.dumps(data, allow_nan=False),))
        result = {"start": data["start"], "watermark": cutoff, "signature": sig,
                  **performance(db, data["start"], cutoff),
                  "horizons": {str(h): performance(db, data["start"], cutoff, h) for h in HORIZONS}}
        for name, cp in data["checkpoints"].items():
            result["models"][name]["open_positions"] = len(cp["positions"])
        db.commit()
        return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/strategy-forward.sqlite")
    p.add_argument("--artifact", default="data/payoff-policy-v1.json")
    p.add_argument("--output", default="reports/strategy-forward.json")
    p.add_argument("--interval", type=float)
    a = p.parse_args()
    if a.interval is not None and a.interval < 1:
        p.error("Interval must be at least one second")
    def publish():
        result = update(a.db, a.state, a.artifact)
        path = Path(a.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix+".tmp")
        tmp.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        tmp.replace(path)
        return result
    if a.interval is None:
        print(json.dumps(publish(), indent=2))
        return
    with exclusive(Path(a.state).with_suffix(".lock")):
        while True:
            try:
                publish()
            except Exception:
                logging.exception("Strategy forward update failed")
            time.sleep(a.interval)


if __name__ == "__main__":
    main()

"""Fail closed before a supervised paper restart with inconsistent accounting."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .build import fingerprint
from .lifecycle_audit import inspect
from .reconcile import reconcile


def validate(state, journals):
    checkpoints = state.get("bot_checkpoints")
    report = state.get("bot_report")
    if not checkpoints and not report:
        return []
    if not checkpoints or not report or not state.get("bot_build_hash"):
        return ["Incomplete persisted bot state"]
    errors = []
    if state["bot_build_hash"] != fingerprint():
        errors.append("Persisted bot build differs from current source")
    models = report.get("models", {})
    if set(checkpoints) != set(models):
        return errors+["Checkpoint and report variants differ"]
    for name, checkpoint in checkpoints.items():
        try:
            errors.extend(f"{name}:{e}" for e in inspect(checkpoint, models[name], journals.get(name, set())))
            if reconcile(models[name])["status"] != "passed":
                errors.append(f"{name}:accounting_failed")
        except (KeyError, TypeError, ValueError):
            errors.append(f"{name}:invalid_persisted_record")
    return errors


def check(path):
    path = Path(path)
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "settings" not in tables:
            return [] if not tables else ["Database has no settings table"]
        state = {k: json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_checkpoints','bot_report','bot_build_hash')")}
        if not state.get("bot_checkpoints") and not state.get("bot_report"):
            return []
        if "bot_events_v3" not in tables:
            return ["Missing paper event journal"]
        journals = {}
        for name, market, ts, event in db.execute("SELECT variant,market,ts,state FROM bot_events_v3"):
            journals.setdefault(name, set()).add((market, ts, event))
        return validate(state, journals)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    a = p.parse_args()
    errors = check(a.db)
    print(json.dumps({"passed": not errors, "errors": errors}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

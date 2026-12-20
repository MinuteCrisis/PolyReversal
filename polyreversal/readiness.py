"""Read-only operational diagnostics for the local paper bot."""
import argparse
import json
import shutil
import sqlite3
import time
from pathlib import Path

from .collector import COINS


def inspect(db, now, max_age=60):
    keys = ("predictor_status", "predictor_heartbeat", "bot_status", "bot_heartbeat",
            "stop", "predictor_stop", "bot_build_hash")
    state = {k: json.loads(v) for k,v in db.execute(
        "SELECT key,value FROM settings WHERE key IN ("+",".join("?" for _ in keys)+")", keys)}
    issues = []
    for prefix in ("predictor", "bot"):
        age = now-state.get(prefix+"_heartbeat", 0)
        if state.get(prefix+"_status") != "running" or age > max_age or age < 0:
            issues.append(prefix+" heartbeat or status unavailable")
    if state.get("stop") or state.get("predictor_stop"):
        issues.append("A stop flag is set")
    by_coin = {}
    for coin in COINS:
        row = db.execute("""SELECT max((SELECT max(s.ts) FROM snapshots s
            WHERE s.market=m.id AND s.ts<=?)) FROM markets m
            WHERE json_extract(m.payload,'$.coin')=?""", (now, coin)).fetchone()
        stamp = row[0]
        age = now-stamp if stamp is not None else None
        by_coin[coin] = {"last_snapshot_age_seconds": age}
        if age is None or age > max_age:
            issues.append(coin+" book is stale or missing")
    unresolved = db.execute("""SELECT count(*) FROM markets WHERE outcome IS NULL
        AND json_extract(payload,'$.end') < ?""", (now-3600,)).fetchone()[0]
    if unresolved:
        issues.append("Markets remain unresolved more than one hour after expiry")
    return {"as_of": now, "status": "attention" if issues else "healthy",
            "issues": issues, "by_coin": by_coin, "overdue_unresolved": unresolved,
            "build_recorded": bool(state.get("bot_build_hash")),
            "scope": "Local paper process health only"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--max-age", type=float, default=60)
    a = p.parse_args()
    if a.max_age <= 0:
        p.error("--max-age must be positive")
    path = Path(a.db).resolve()
    with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
        result = inspect(db, time.time(), a.max_age)
    result["free_disk_bytes"] = shutil.disk_usage(path.parent).free
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

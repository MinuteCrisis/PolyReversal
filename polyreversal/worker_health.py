"""Read-only paper worker health checks. Does not restart or modify services."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def inspect(path, now, max_age=180, integrity=False):
    path = Path(path)
    if not path.is_file():
        return {"status": "missing"}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
            db.execute("BEGIN")
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            result = {"status": "ok"}
            if integrity:
                result["quick_check"] = db.execute("PRAGMA quick_check").fetchone()[0]
                if result["quick_check"] != "ok":
                    result["status"] = "integrity_error"
            if "snapshots" in tables:
                stamp = db.execute("SELECT max(ts) FROM snapshots").fetchone()[0]
                result["snapshot_watermark"] = stamp
            if "settings" in tables:
                settings = {k: json.loads(v) for k, v in db.execute(
                    "SELECT key,value FROM settings WHERE key IN ('bot_heartbeat','predictor_heartbeat','bot_status','predictor_status')")}
                result["settings"] = settings
            if "shadow" in tables:
                row = db.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
                result["shadow_watermark"] = json.loads(row[0]).get("watermark") if row else None
            stamps = {k: v for k, v in result.items() if k.endswith("_watermark")}
            stamps.update({k: v for k, v in result.get("settings", {}).items() if k.endswith("_heartbeat")})
            result["age_seconds"] = {k: round(now-v, 1) if isinstance(v, (int, float)) else None for k,v in stamps.items()}
            if not stamps or any(not isinstance(v, (int, float)) or not 0 <= now-v <= max_age for v in stamps.values()):
                if result["status"] == "ok":
                    result["status"] = "stale_or_unknown"
            return result
    except (OSError, sqlite3.Error, ValueError, TypeError) as exc:
        return {"status": "error", "error": str(exc)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("databases", nargs="+")
    p.add_argument("--max-age", type=float, default=180)
    p.add_argument("--integrity", action="store_true")
    args = p.parse_args()
    now = time.time()
    result = {path: inspect(path, now, args.max_age, args.integrity) for path in args.databases}
    print(json.dumps(result, indent=2))
    raise SystemExit(int(any(r["status"] != "ok" for r in result.values())))


if __name__ == "__main__":
    main()

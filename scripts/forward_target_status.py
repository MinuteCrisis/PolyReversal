"""Read-only daily target monitoring for the running paper database."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path


def inspect(path, now=None, target=2):
    if target <= 0:
        raise ValueError("Target must be positive")
    now = time.time() if now is None else now
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        state = {k:json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_report','bot_heartbeat','predictor_heartbeat')")}
        report = state.get("bot_report", {})
        models = {}
        for name, model in report.get("models", {}).items():
            daily = model.get("daily", {})
            models[name] = {"starting":model.get("starting"), "ending_cost_basis":model.get("ending"),
                "net":model.get("net_profit"), "daily_realized":daily,
                "days_meeting_target":sum(v >= target for v in daily.values()),
                "open_positions":len(model.get("open_positions", []))}
        return {"target":target, "observed_at":now, "heartbeat_age_seconds":{
            k:now-state[k] for k in ("bot_heartbeat", "predictor_heartbeat") if k in state},
            "models":models, "warning":"Paper accounting; daily values may be partial and omit zero-trade days."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/predictor-live.sqlite")
    args = parser.parse_args()
    print(json.dumps(inspect(args.db), indent=2))

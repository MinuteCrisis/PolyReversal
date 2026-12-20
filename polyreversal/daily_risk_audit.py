"""Audit potential daily-loss overshoot from concurrent paper positions."""
import argparse
import json
import sqlite3
from collections import defaultdict
from pathlib import Path


def audit(model, daily_loss=2, daily_fraction=None):
    if daily_loss <= 0 or (daily_fraction is not None and not 0 < daily_fraction <= 1):
        raise ValueError("Invalid daily loss limit")
    events = []
    missing = 0
    for trade in model["trade_details"]:
        timeline = trade.get("timeline", [])
        opened = next((x["ts"] for x in timeline if x["state"] in
                       ("WAITING_FOR_REVERSAL", "FIRST_LEG_FILLED")), None)
        closed = next((x["ts"] for x in reversed(timeline) if x["state"] == "COMPLETED"), None)
        if opened is None or closed is None:
            missing += 1
            continue
        events.extend([(opened, 1, trade["market"], trade["first_leg_cost"]),
                       (closed, 0, trade["market"], trade["pnl"])])
    for position in model.get("open_positions", []):
        opened = next((x["ts"] for x in position.get("timeline", []) if x["state"] in
                       ("WAITING_FOR_REVERSAL", "FIRST_LEG_FILLED")), None)
        if opened is not None:
            events.append((opened, 1, position["market"], position["cost"]))
    active = {}
    day = None
    cumulative = today = 0.0
    limit = daily_loss
    flagged = []
    for ts, kind, market, value in sorted(events):
        utc_day = int(ts//86400)
        if day != utc_day:
            day, today = utc_day, 0.0
            limit = daily_fraction*(model["starting"]+cumulative) if daily_fraction else daily_loss
        if kind == 0:
            active.pop(market, None)
            cumulative += value
            today += value
        else:
            exposure = sum(active.values())
            headroom = max(0.0, limit+today-exposure)
            if value > headroom+1e-9:
                flagged.append({"market": market, "ts": ts, "first_leg_cost": value,
                                "other_first_leg_cost": exposure, "realized_today": today,
                                "daily_limit": limit, "headroom": headroom})
            active[market] = value
    return {"flagged_entries": len(flagged), "entries": flagged,
            "missing_timelines": missing,
            "warning": "Conservative first-leg cost exposure estimate. Partial exits, hedges "
                       "and pending orders are not reconstructed. This is a risk diagnostic, "
                       "not a replay of an alternative policy."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--model", default="baseline")
    a = p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        state = {k: json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_report','bot_settings')")}
    config = state["bot_settings"]["variants"][a.model]
    fraction = config.get("daily_loss_fraction") if config.get("sizing_mode") == "equity" else None
    result = audit(state["bot_report"]["models"][a.model], config.get("daily_loss", 2), fraction)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

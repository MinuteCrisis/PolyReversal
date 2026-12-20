"""Check persisted paper positions, report and event journal after restart."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def inspect(checkpoint, report, journal):
    errors = []
    trades = checkpoint.get("trades", [])
    positions = checkpoint.get("positions", {})
    if len(trades) != report["trades"] or len(positions) != len(report["open_positions"]):
        errors.append("report_checkpoint_count_mismatch")
    for record in [*trades, *positions.values()]:
        timeline = record.get("timeline", [])
        market = record["market"]
        if not timeline:
            errors.append(f"{market}:missing_timeline")
            continue
        if any(a["ts"] > b["ts"] for a,b in zip(timeline, timeline[1:])):
            errors.append(f"{market}:nonmonotonic_timeline")
        for event in timeline:
            if (market, event["ts"], event["state"]) not in journal:
                errors.append(f"{market}:missing_journal:{event['state']}")
        if market in positions and timeline[-1]["state"] == "COMPLETED":
            errors.append(f"{market}:completed_position_still_open")
    for trade in trades:
        if not trade.get("timeline") or trade["timeline"][-1]["state"] != "COMPLETED":
            errors.append(f"{trade['market']}:missing_completion")
    return errors


def run(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        settings = {k: json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_checkpoints','bot_report')")}
        if not settings.get("bot_checkpoints") or not settings.get("bot_report"):
            return {"status": "unavailable"}
        journals = {}
        for name, market, ts, state in db.execute("SELECT variant,market,ts,state FROM bot_events_v3"):
            journals.setdefault(name, set()).add((market, ts, state))
        errors = {name: inspect(cp, settings["bot_report"]["models"][name], journals.get(name, set()))
                  for name, cp in settings["bot_checkpoints"].items()}
        return {"status": "failed" if any(errors.values()) else "passed", "errors": errors,
                "scope": "Stored checkpoints and journal consistency. Does not prove missing "
                         "market data was processed or actual order reconciliation."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    a = p.parse_args()
    result = run(a.db)
    print(json.dumps(result, indent=2))
    if result["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()

"""Export persisted paper execution records without modifying the source."""
import argparse
import csv
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

FIELDS = ("policy", "market", "coin", "side", "event_type", "timestamp", "state",
          "leg", "action", "quantity", "notional", "fee", "pnl", "reason")


def records(closed, opened, policy):
    for status, items in (("closed", closed), ("open", opened)):
        for item in items:
            base = {"policy": policy, "market": item["market"], "coin": item.get("coin"),
                    "side": item.get("side")}
            for event in item.get("timeline", []):
                yield {**base, "event_type": "transition", "timestamp": event["ts"],
                       "state": event["state"]}
            for fill in item.get("fills", []):
                yield {**base, "event_type": "fill", "timestamp": fill["ts"],
                       "side": fill.get("side", base["side"]),
                       **{k: fill.get(k) for k in ("leg", "action", "quantity", "notional", "fee")}}
            completed = next((e["ts"] for e in reversed(item.get("timeline", []))
                              if e["state"] == "COMPLETED"), None)
            yield {**base, "event_type": status, "timestamp": completed, "pnl": item.get("pnl"),
                   "reason": item.get("reason")}


def load(path, shadow=False, policy=None):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        if shadow:
            row = db.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
            if not row:
                raise ValueError("Shadow has not started")
            data = json.loads(row[0])["checkpoints"]
            if policy is None:
                policy = next(iter(data))
            checkpoint = data[policy]
            return records(checkpoint["trades"], checkpoint["positions"].values(), policy)
        row = db.execute("SELECT value FROM settings WHERE key='bot_report'").fetchone()
        if not row:
            raise ValueError("No saved paper report")
        models = json.loads(row[0])["models"]
        policy = policy or "baseline"
        model = models[policy]
        return records(model["trade_details"], model["open_positions"], policy)


def export(rows, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    count = 0
    try:
        with tempfile.NamedTemporaryFile(mode="w", newline="", encoding="utf-8",
                                         dir=output.parent, delete=False) as handle:
            temp = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
                count += 1
        temp.replace(output)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return count


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--shadow", action="store_true")
    p.add_argument("--policy")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    if Path(a.db).resolve() == Path(a.output).resolve():
        p.error("Output must differ from source")
    try:
        count = export(load(a.db, a.shadow, a.policy), a.output)
    except (KeyError, ValueError, sqlite3.Error) as exc:
        p.error(str(exc))
    print(json.dumps({"rows": count, "output": a.output}))


if __name__ == "__main__":
    main()

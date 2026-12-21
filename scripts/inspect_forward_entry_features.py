"""Extract entry-time features for closed paper trades without future snapshots."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from polyreversal.models import Snapshot
from polyreversal.predictor import features
from polyreversal.simulator import Config


def inspect(path, model="baseline"):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        state = {k:json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_report','bot_settings')")}
        config = Config(**state["bot_settings"]["variants"][model])
        rows = []
        for trade in state["bot_report"]["models"][model]["trade_details"]:
            decision = next((t["ts"] for t in trade.get("timeline", [])
                             if t["state"] == "FIRST_ORDER_PENDING"), None)
            if decision is None:
                rows.append({"market":trade["market"], "status":"missing_decision"})
                continue
            history = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? AND ts<=? ORDER BY ts", (trade["market"], decision))]
            if not history or history[-1].ts > decision or not history[-1].book(trade["side"]).asks:
                rows.append({"market":trade["market"], "status":"missing_features"})
                continue
            rows.append({"market":trade["market"], "coin":trade["coin"], "side":trade["side"],
                "decision_ts":decision, "last_snapshot_ts":history[-1].ts,
                "history_seconds":history[-1].ts-history[0].ts,
                "features":features(history, trade["side"], config), "realized_pnl":trade["pnl"]})
        return {"model":model, "trades":rows, "warning":"Features use only snapshots at or before the decision. "
                "Closed-trade sample is selected and cannot validate a gate."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/predictor-live.sqlite")
    parser.add_argument("--model", default="baseline")
    args = parser.parse_args()
    result = inspect(args.db, args.model)
    Path("reports").mkdir(exist_ok=True)
    Path("reports/forward-entry-features.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("Inspected", len(result["trades"]), "closed trades")

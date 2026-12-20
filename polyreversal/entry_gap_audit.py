"""Compare causal entry-time hedge gaps for closed paper shadow trades."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .models import Snapshot, fee, max_buy_price, opposite
from .simulator import Config


def features(snapshot, side, entry_cost, target):
    book = snapshot.book(opposite(side))
    limit = max_buy_price(target-entry_cost, snapshot.fee_rate)
    ask = book.asks[0].price if book.asks else None
    return {"remaining_seconds": snapshot.end-snapshot.ts, "entry_unit_cost": entry_cost,
            "opposite_ask": ask, "hedge_limit": limit,
            "required_ask_drop": max(0, ask-limit) if ask is not None else None,
            "reference_source": snapshot.reference_source,
            "reference_distance": (snapshot.underlying/snapshot.opening-1
                if snapshot.underlying and snapshot.opening else None)}


def run(source, state, target=.97):
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as db, \
            closing(sqlite3.connect(Path(state).resolve().as_uri()+"?mode=ro", uri=True)) as shadow:
        db.execute("BEGIN")
        data = json.loads(shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()[0])
        results = {}
        for name, cp in data["checkpoints"].items():
            records = []
            for trade in cp["trades"]:
                entry = next((f for f in trade.get("fills", []) if f.get("leg") == "entry"), None)
                if not entry:
                    continue
                row = db.execute("SELECT payload FROM snapshots WHERE market=? AND ts=?",
                                 (trade["market"], entry["ts"])).fetchone()
                if row is None or not trade.get("first_leg_shares"):
                    continue
                snap = Snapshot.parse(json.loads(row[0]))
                unit = trade["first_leg_cost"]/trade["first_leg_shares"]
                records.append({"coin": trade["coin"], "market": trade["market"],
                                "ts": entry["ts"], "pnl": trade["pnl"],
                                "completed_pair": trade.get("completed_pair"),
                                "features": features(snap, trade["side"], unit, target)})
            results[name] = {"closed": len(cp["trades"]), "with_entry_evidence": len(records),
                             "records": records}
    return {"watermark": data["watermark"], "target": target, "models": results,
            "warning": "Entry features use only the entry fill snapshot. Target is a fixed "
                       "diagnostic ceiling, not necessarily the active target. Small samples "
                       "cannot establish a predictive rule."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--target", type=float, default=.97)
    a = p.parse_args()
    if not 0 < a.target < 1:
        p.error("Target must be between zero and one")
    print(json.dumps(run(a.db, a.state, a.target), indent=2))


if __name__ == "__main__":
    main()

"""Forward-test a fixed entry/hedge threshold pair on recorded books."""
import argparse
import json
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

from .entry_grid import summarize
from .models import Snapshot
from .predictor import opportunities
from .simulator import Config


def evaluate(artifact, db_path):
    start = artifact["forward_start"]
    histories, outcomes, times = [], {}, {}
    with sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        for market, outcome, available in db.execute("""SELECT id,outcome,resolved_at FROM markets
                WHERE outcome IS NOT NULL AND id IN (SELECT market FROM snapshots WHERE ts>=?)""", (start,)):
            h = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            if h and h[0].start >= start:
                histories.append(h)
                outcomes[market] = outcome
                times[market] = available or 0
    if not histories:
        return {"status": "waiting_for_settled_forward_markets", "forward_start": start}
    policies = {}
    all_markets = set()
    for name, settings in (("baseline", artifact["baseline"]), ("candidate", artifact["candidate"])):
        rows = []
        config = replace(Config(), **settings)
        for h in histories:
            rows.extend(opportunities(h, outcomes, times, config, max_gap=15))
        all_markets.update(r["market"] for r in rows)
        policies[name] = summarize(rows)
    if not all_markets:
        return {"status": "waiting_for_eligible_forward_markets", "forward_start": start}
    for result in policies.values():
        result["net_pnl_per_union_market"] = result["net_pnl"]/len(all_markets)
    return {"status": "evaluated", "forward_start": start, "union_markets": len(all_markets),
            "policies": policies, "warning": "Independent signal simulations, not a capital-constrained portfolio."}


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--grid-report", required=True)
    f.add_argument("--artifact", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("--artifact", required=True)
    e.add_argument("--db", required=True)
    e.add_argument("--output", required=True)
    args = p.parse_args()
    if args.command == "freeze":
        report = json.loads(Path(args.grid_report).read_text(encoding="utf-8"))
        if not report.get("alternative_passed_selection"):
            raise ValueError("No alternative passed historical selection")
        entry, target = report["selected"]
        now = time.time()
        artifact = {"frozen_at": now, "forward_start": (int(now)//900+1)*900,
                    "baseline": {"entry": .2, "pair_target": .8},
                    "candidate": {"entry": entry, "pair_target": target},
                    "mode": "research_shadow_only"}
        with Path(args.artifact).open("x", encoding="utf-8") as f:
            json.dump(artifact, f, indent=2)
        print(json.dumps(artifact, indent=2))
    else:
        artifact = json.loads(Path(args.artifact).read_text(encoding="utf-8"))
        report = evaluate(artifact, args.db)
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

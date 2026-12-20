"""Audit hindsight pair-quote candidates against causal prearmed decisions."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from .models import Snapshot
from .reversal_graph_audit import inspect
from .simulator import Config


def run(db_path, study_path):
    study = json.loads(Path(study_path).read_text(encoding="utf-8"))
    candidates = [r for r in study["records"] if r["status"] == "pair_quote"]
    rows, reasons = [], Counter()
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        for candidate in candidates:
            mid = candidate["market"]
            market = db.execute("SELECT outcome,resolved_at FROM markets WHERE id=?", (mid,)).fetchone()
            if not market:
                rows.append({"market": mid, "error": "missing_market"})
                continue
            history = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (mid,))]
            if not history:
                rows.append({"market": mid, "error": "missing_books"})
                continue
            graph = inspect(history, Config(), market[0], market[1], max(market[1], history[-1].ts)+1)
            isolated = graph.get("isolated_baseline", {})
            why = isolated.get("diagnostic_reasons", [])
            reasons.update(why)
            rows.append({"market": mid, "coin": candidate["coin"], "reasons": why,
                         "events": isolated.get("events", {}),
                         "isolated_net_pnl": isolated.get("net_pnl"),
                         "latency_depth_candidate": graph.get("latency_depth_candidate"),
                         "attribution": isolated.get("failure_attribution")})
    return {"candidates": len(candidates), "reason_counts": dict(reasons), "markets": rows,
            "warning": "Hindsight selection and isolated capital. Reasons can overlap. "
                       "Portfolio competition and actual fills require separate evidence."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/historical-polyorderbooks-15m.sqlite")
    p.add_argument("--study", default="reports/historical-reversal-stats.json")
    p.add_argument("--output", default="reports/historical-candidate-audit.json")
    a = p.parse_args()
    result = run(a.db, a.study)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result["reason_counts"]))


if __name__ == "__main__":
    main()

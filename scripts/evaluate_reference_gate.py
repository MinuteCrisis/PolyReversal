"""Test a predeclared directional reference gate using causal entry features."""
import json
import math
import hashlib
import sqlite3
from contextlib import closing
from dataclasses import asdict
from itertools import groupby
from pathlib import Path

from polyreversal.continuous_history import inventory, open_source, select_markets, stream
from polyreversal.historical_metrics import summarize
from polyreversal.models import Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.predictor import FEATURES
from polyreversal.simulator import Config


def policy(require_reference):
    weights = {"reference_distance":1, "reference_missing":-10 if require_reference else 1}
    return {"config":asdict(Config()), "threshold":.500001,
            "model":{"features":list(FEATURES), "means":[0]*len(FEATURES),
                     "scales":[.001 if k == "reference_distance" else 1 for k in FEATURES],
                     "weights":[weights.get(k,0) for k in FEATURES], "bias":0}}


def after_cutoff(markets, cutoff):
    return [m for m in markets if cutoff is None or m[4] >= cutoff]


def frozen_cutoff(manifest):
    expected = {"baseline":None, "reference_required":policy(True), "missing_allowed":policy(False)}
    if manifest.get("policies") != expected:
        raise ValueError("Frozen policies differ from current implementation")
    cutoff = float(manifest["cutoff"])
    if not math.isfinite(cutoff) or cutoff <= 0:
        raise ValueError("Invalid frozen cutoff")
    return cutoff


def forward_coverage(path, cutoff):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        markets, resolved = db.execute("""SELECT count(*), count(outcome) FROM markets
            WHERE json_extract(payload,'$.start') >= ?""", (cutoff,)).fetchone()
        snapshots, latest = db.execute("SELECT count(*),max(ts) FROM snapshots WHERE ts >= ?",
                                       (cutoff,)).fetchone()
        return {"markets_started":markets, "resolved_markets":resolved,
                "snapshots_since_cutoff":snapshots, "latest_snapshot_ts":latest}


def run(path, cutoff=None):
    policies = {"baseline":None, "reference_required":policy(True),
                "missing_allowed":policy(False)}
    with closing(open_source(path)) as db:
        selected, _ = select_markets([inventory(db)])
        selected = after_cutoff(selected, cutoff)
        if not selected:
            return {"status":"no_resolved_markets", "cutoff":cutoff,
                    "coverage":forward_coverage(path, cutoff) if cutoff is not None else None}
        outcomes = {m:o for _,m,o,_,_,_ in selected}
        times = {m:t for _,m,_,t,_,_ in selected}
        checkpoints = {}
        for hour, group in groupby(stream(db, set(outcomes), 0), key=lambda e: math.floor(e[0]/3600)):
            rows = [Snapshot.parse(json.loads(p)) for _,_,_,p in group]
            for name, predictor in policies.items():
                result = PrearmedHedgeSimulator(Config(), predictor=predictor).run(rows, outcomes,
                    as_of=math.nextafter((hour+1)*3600., -math.inf), resolution_times=times,
                    checkpoint=checkpoints.get(name), save_checkpoint=True)
                checkpoints[name] = result["checkpoint"]
        start = min(x[4] for x in selected)
        end = max(max(times.values()), max(x[5] for x in selected)+60)+1
        results = {}
        for name, predictor in policies.items():
            result = PrearmedHedgeSimulator(Config(), predictor=predictor).run([], outcomes,
                as_of=end, resolution_times=times, checkpoint=checkpoints[name], save_checkpoint=True)
            results[name] = summarize(result, start, end, bootstrap=500)
        signature = hashlib.sha256(json.dumps(policies, sort_keys=True).encode()).hexdigest()
        return {"status":"forward_evaluation" if cutoff is not None else "exploratory",
                "cutoff":cutoff, "policy_sha256":signature, "source":str(path), "results":results,
                "warning":"First eligible signal only. Reference availability and source quality vary. "
                          "This archive is reused; no independent validation is implied."}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/historical-polyorderbooks-15m.sqlite")
    parser.add_argument("--output", default="reports/reference-gate.json")
    parser.add_argument("--cutoff", type=float, help="UTC epoch; include only markets starting at or after this frozen time")
    parser.add_argument("--freeze", type=Path, help="Read and verify a saved policy freeze")
    args = parser.parse_args()
    if args.freeze:
        if args.cutoff is not None:
            parser.error("Use either --freeze or --cutoff")
        args.cutoff = frozen_cutoff(json.loads(args.freeze.read_text(encoding="utf-8-sig")))
    result = run(args.db, args.cutoff)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    for name, row in result.get("results", {}).items():
        print(name, row["realized_net_pnl"], row["closed_trades"])

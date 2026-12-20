"""Combine frozen shadow validation with supplemental book coverage evidence."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import prearmed_forward  # Register prearmed policy with the frozen gate.
from . import prearmed_budget_forward
from . import prearmed_sell_stop_forward
from . import shadow_forward
from .collector import COINS
from .forward_gate import DAY
from .strict_coverage import measure


def decide(gate, coverage, manifest, now):
    reasons = []
    start, end = manifest["start"], manifest["end"]
    if start % DAY or end % DAY or end-start < 30*DAY or end-start != manifest["days"]*DAY:
        reasons.append("invalid_validation_window")
    if now < end:
        reasons.append("validation_window_incomplete")
    if gate.get("status") != "window_complete" or gate.get("statistical_gate_passed") is not True:
        reasons.append("frozen_gate_not_passed")
    if coverage is None or "coverage" not in coverage or "low_coverage_days" not in coverage:
        reasons.append("coverage_evidence_missing")
    else:
        expected = {str(d) for d in range(int(start//DAY), int(end//DAY))}
        observed = coverage["coverage"]
        complete = set(observed) == expected
        if complete:
            for values in observed.values():
                if set(values) != set(COINS) or not all(
                        isinstance(v, (int, float)) and 0 <= v <= 1.00000001 for v in values.values()):
                    complete = False
                    break
                if min(values.values()) < .80 or sum(values.values())/len(COINS) < .90:
                    complete = False
                    break
        if not complete or coverage["low_coverage_days"]:
            reasons.append("insufficient_strict_coverage")
    return {"promotion_evidence_passed": not reasons, "reasons": reasons,
            "frozen_gate": gate, "strict_coverage": coverage,
            "warning": "Evidence check only. Operator eligibility and execution readiness "
                       "require separate verification."}


def run(path, manifest, now=None):
    now = time.time() if now is None else now
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        gate = shadow_forward.evaluate(db, manifest, now)
        coverage = None
        if now >= manifest["end"] and gate.get("status") == "window_complete":
            coverage = measure(db, manifest["start"], manifest["end"])
    return decide(gate, coverage, manifest, now)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--manifest", required=True)
    a = p.parse_args()
    try:
        manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
        result = run(a.db, manifest)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        print(json.dumps({"promotion_evidence_passed": False, "error": str(exc)}, indent=2))
        raise SystemExit(1)
    print(json.dumps(result, indent=2, allow_nan=False))
    if not result["promotion_evidence_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

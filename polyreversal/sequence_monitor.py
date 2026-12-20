"""Periodically evaluate a fixed shadow artifact while public collection runs."""
import argparse
import json
import time
import traceback
from pathlib import Path
from unittest.mock import patch

from .frozen_sequence import forward
from .frozen_entry import evaluate as evaluate_entry
from .predictor_monitor import collection_state
from . import sequential_research


def diagnostic_forward(artifact, db):
    """Keep the monitor useful when an immutable policy encounters bad books.

    A result with exclusions is diagnostic and cannot serve as frozen validation.
    """
    original = sequential_research.candidates
    excluded = []

    def guarded(history, *args, **kwargs):
        try:
            return original(history, *args, **kwargs)
        except IndexError:
            if not any(not s.up.asks or not s.down.asks for s in history):
                raise
            excluded.append(history[0].market)
            return []

    with patch.object(sequential_research, "candidates", guarded):
        report = forward(artifact, db)
    if excluded:
        report = {"status": "diagnostic_incomplete_books_excluded", "partial_result": report,
                  "excluded_markets": sorted(set(excluded)),
                  "warning": "Not a valid complete frozen evaluation."}
    return report


def run(db, artifact_path, directory, interval, entry_path=None):
    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
    entry = json.loads(entry_path.read_text(encoding="utf-8")) if entry_path else None
    directory.mkdir(parents=True, exist_ok=True)
    while True:
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        try:
            report = diagnostic_forward(artifact, db)
            if entry:
                report["entry_threshold_experiment"] = evaluate_entry(entry, db)
            report["observed_at"] = time.time()
            suffix = ".diagnostic.json" if report["status"] == "diagnostic_incomplete_books_excluded" else ".json"
            path = directory/(stamp+suffix)
            path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        except Exception:
            (directory/(stamp+".error.txt")).write_text(traceback.format_exc(), encoding="utf-8")
        state = collection_state(db)
        deadline = state["predictor_deadline"]
        if state.get("predictor_status") in ("stopped", "finished") or time.time() >= deadline+120:
            return
        time.sleep(min(interval, max(1, deadline+120-time.time())))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", type=Path, default=Path("data/predictor-live.sqlite"))
    p.add_argument("--artifact", type=Path, required=True)
    p.add_argument("--entry-artifact", type=Path)
    p.add_argument("--reports", type=Path, default=Path("reports/sequence-monitor"))
    p.add_argument("--interval", type=float, default=900)
    args = p.parse_args()
    if args.interval < 60:
        p.error("Interval must be at least 60 seconds")
    run(args.db, args.artifact, args.reports, args.interval, args.entry_artifact)


if __name__ == "__main__":
    main()

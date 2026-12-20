"""Periodically audit and train on settled public-data signals."""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path


def collection_state(path):
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as db:
        settings = dict(db.execute("SELECT key,value FROM settings WHERE key LIKE 'predictor_%'"))
    return {k: json.loads(v) for k,v in settings.items()}


def run(db, directory, interval):
    directory.mkdir(parents=True, exist_ok=True)
    model = directory/"frozen-model.json"
    while True:
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        report = directory/(stamp+".json")
        audit = directory/(stamp+".jsonl")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        command = [sys.executable, "-m", "polyreversal.predictor", "--db", str(db),
                   "--output", str(report), "--audit-output", str(audit),
                   "--model-output", str(model), "--walk-forward"]
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL, creationflags=flags)
        if model.exists():
            forward = directory/(stamp+"-forward.json")
            with forward.open("w", encoding="utf-8") as output:
                subprocess.run([sys.executable, "-m", "polyreversal.predictor_replay",
                                "--db", str(db), "--model", str(model), "--forward"],
                               check=True, stdout=output, creationflags=flags)
        state = collection_state(db)
        if state.get("predictor_status") in ("stopped", "finished") or time.time() >= state["predictor_deadline"]:
            return
        time.sleep(interval)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", type=Path, default=Path("data/predictor-live.sqlite"))
    p.add_argument("--reports", type=Path, default=Path("reports/predictor-monitor"))
    p.add_argument("--interval", type=float, default=3600)
    args = p.parse_args()
    if args.interval < 60:
        p.error("--interval must be at least 60 seconds")
    run(args.db, args.reports, args.interval)


if __name__ == "__main__":
    main()

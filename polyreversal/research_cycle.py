"""Repeat read-only, causal opportunity research as fresh books arrive."""
import argparse
import json
import logging
import os
import time
from pathlib import Path

from .opportunity_audit import run
from .return_policy import evaluate

log = logging.getLogger(__name__)


def cycle(db, output, start=None, max_gap=15, prior=15):
    cutoff = time.time()
    audit = run(db, start=start, end=cutoff, max_gap=max_gap)
    if audit["status"] != "evaluated":
        return audit
    rows = [{"market": r["market"], "coin": r["coin"], "ts": r["signal_ts"],
             "available": r["available"], "features": r["features"], "pnl": r["pnl"]}
            for r in audit["signals"] if "pnl" in r and r.get("available") is not None
            and r["available"] > r["signal_ts"]]
    policy = evaluate(rows, prior=prior)
    report = {"cutoff": cutoff, "start": audit["start"], "audit": audit["overall"],
              "by_coin": audit["by_coin"], "causal_policy": policy,
              "warning": "Isolated simulated signals. Incomplete paths are excluded, which can bias "
                         "results. No running policy is changed."}
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix+".tmp")
    temp.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(temp, output)
    with output.with_suffix(".jsonl").open("a", encoding="utf-8") as f:
        summary = {k: v for k,v in policy.items() if k != "decisions"}
        f.write(json.dumps({"cutoff": cutoff, "audit": audit["overall"],
                            "policy": summary}, allow_nan=False)+"\n")
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--output", default="reports/research-cycle.json")
    p.add_argument("--start", type=float)
    p.add_argument("--max-gap", type=float, default=15)
    p.add_argument("--prior", type=int, default=15)
    p.add_argument("--interval", type=float, help="Repeat after this many seconds")
    a = p.parse_args()
    if a.prior < 1 or a.max_gap <= 0 or (a.interval is not None and a.interval < 1):
        p.error("prior, max-gap and interval must be positive")
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            result = cycle(a.db, a.output, a.start, a.max_gap, a.prior)
            log.info("Research cycle: %s", result.get("audit", result))
        except Exception:
            if a.interval is None:
                raise
            log.exception("Research cycle failed")
        if a.interval is None:
            return
        time.sleep(a.interval)


if __name__ == "__main__":
    main()

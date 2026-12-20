"""Read-only reference ingestion latency and coverage diagnostics."""
import argparse
import json
import sqlite3
import time
from collections import defaultdict
from pathlib import Path


def summarize(delays):
    if not delays:
        return {"count": 0}
    values = sorted(delays)
    def quantile(p):
        return values[int(p*(len(values)-1))]
    return {"count": len(values), "median_seconds": quantile(.5),
            "p95_seconds": quantile(.95), "max_seconds": values[-1],
            "negative_delay_count": sum(v < 0 for v in values),
            "over_five_seconds": sum(v > 5 for v in values)}


def inspect(db, since):
    present = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                         "AND name='reference_receipts'").fetchone()
    if not present:
        return {"status": "receipt_tracking_unavailable"}
    groups = defaultdict(lambda: {"events": 0, "delays": []})
    for coin, source, ts, received in db.execute("""SELECT p.coin,p.source,p.ts,r.received
        FROM reference_prices p LEFT JOIN reference_receipts r
        ON r.coin=p.coin AND r.source=p.source AND r.ts=p.ts WHERE p.ts>=?""", (since,)):
        group = groups[(coin, source)]
        group["events"] += 1
        if received is not None:
            group["delays"].append(received-ts)
    return {"status": "evaluated", "since": since,
            "sources": {coin+"/"+source: {"events": g["events"],
                "without_receipt": g["events"]-len(g["delays"]),
                "latency": summarize(g["delays"])} for (coin, source),g in groups.items()},
            "warning": "Receipt is local database ingestion time. Clock skew affects delays. "
                       "Legacy events have no recorded receipt time."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=24)
    a = p.parse_args()
    if a.hours <= 0:
        p.error("Hours must be positive")
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        result = inspect(db, time.time()-a.hours*3600)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Inventory timestamp and settlement provenance without modifying source databases."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def inventory(path, cutoff=None):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        where = " WHERE json_extract(payload,'$.end')<=?" if cutoff else ""
        args = (cutoff,) if cutoff else ()
        row = db.execute("""SELECT count(*),sum(outcome IN ('UP','DOWN')),
            sum(lower(coalesce(json_extract(payload,'$.rules'),'')) LIKE '%chainlink%'
                AND lower(coalesce(json_extract(payload,'$.rules'),'')) LIKE '%twap%'),
            min(json_extract(payload,'$.start')),max(json_extract(payload,'$.end')),
            count(distinct date(json_extract(payload,'$.start'),'unixepoch')) FROM markets"""+where, args).fetchone()
        snap = db.execute("SELECT count(*),min(ts),max(ts) FROM snapshots"+
                          (" WHERE ts<=?" if cutoff else ""), args).fetchone()
        refs = db.execute("SELECT source,count(*),min(ts),max(ts) FROM reference_prices"+
                          (" WHERE ts<=?" if cutoff else "")+" GROUP BY source", args).fetchall()
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        receipt = (db.execute("SELECT count(*) FROM reference_receipts"+
                   (" WHERE ts<=?" if cutoff else ""), args).fetchone()[0]
                   if "reference_receipts" in tables else None)
        return {"path": str(path), "cutoff": cutoff, "markets": row[0], "resolved": row[1],
                "chainlink_twap_rule_labels": row[2], "market_start_min": row[3],
                "market_end_max": row[4], "market_start_dates": row[5], "snapshots": snap[0],
                "snapshot_min": snap[1], "snapshot_max": snap[2],
                "references": [{"source": r[0], "count": r[1], "first": r[2], "last": r[3]} for r in refs],
                "receipt_rows": receipt, "independent_days_verified": 0}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", nargs="+", required=True)
    p.add_argument("--cutoff", type=float)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = [inventory(path, a.cutoff) for path in a.db]
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

"""Read-only time coverage audit for recorded campaign books."""
import argparse
import json
import sqlite3
import time
from pathlib import Path

from .collector import COINS


def coverage(stamps, start, end, max_hold=5):
    """Count seconds covered by observations held for at most max_hold seconds."""
    if max_hold <= 0 or end < start:
        raise ValueError("Invalid coverage interval")
    covered = reference = 0.0
    cursor = start
    largest_gap = 0.0
    count = 0
    previous = None
    for ts, has_reference in stamps:
        if not start <= ts < end:
            continue
        if previous is not None:
            if ts < previous[0]:
                raise ValueError("Observations must be chronological")
            a, ref = previous
            duration = max(0, min(ts, a+max_hold, end)-a)
            covered += duration
            reference += duration if ref else 0
            cursor = a+duration
        largest_gap = max(largest_gap, ts-cursor)
        previous = (ts, has_reference)
        count += 1
    if previous is not None:
        a, ref = previous
        duration = max(0, min(end, a+max_hold)-a)
        covered += duration
        reference += duration if ref else 0
        cursor = a+duration
    largest_gap = max(largest_gap, end-cursor)
    return {"snapshots": count, "covered_seconds": covered, "reference_seconds": reference,
            "largest_uncovered_gap_seconds": largest_gap}


def audit(db, start, end, coins=COINS, max_hold=5):
    if end <= start:
        raise ValueError("Empty audit interval")
    expected = list(range(int(start)//900*900, int(end-0.000001)//900*900+1, 900))
    expected_set = set(expected)
    known = {}
    for market, payload in db.execute("SELECT id,payload FROM markets"):
        m = json.loads(payload)
        if m.get("coin") in coins and m.get("start") in expected_set:
            known[(m["coin"], m["start"])] = market
    totals, worst = {}, []
    for coin in coins:
        total = {"candidate_intervals": len(expected), "observed_intervals": 0,
                 "expected_seconds": 0, "covered_seconds": 0, "reference_seconds": 0, "snapshots": 0}
        for interval in expected:
            a, b = max(start, interval), min(end, interval+900)
            total["expected_seconds"] += b-a
            market = known.get((coin, interval))
            stamps = () if market is None else db.execute(
                """SELECT ts, json_extract(payload,'$.underlying') IS NOT NULL
                   FROM snapshots WHERE market=? AND ts>=? AND ts<? ORDER BY ts""", (market, a, b))
            result = coverage(stamps, a, b, max_hold)
            total["observed_intervals"] += int(result["snapshots"] > 0)
            for k in ("covered_seconds", "reference_seconds", "snapshots"):
                total[k] += result[k]
            worst.append({"coin": coin, "start": interval,
                          "uncovered_seconds": b-a-result["covered_seconds"],
                          "largest_uncovered_gap_seconds": result["largest_uncovered_gap_seconds"]})
        total["coverage_fraction"] = total["covered_seconds"]/total["expected_seconds"]
        total["reference_fraction"] = total["reference_seconds"]/total["expected_seconds"]
        totals[coin] = total
    return {"by_coin": totals, "worst_intervals": sorted(
        worst, key=lambda x: x["uncovered_seconds"], reverse=True)[:20]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/validation-30d.sqlite")
    p.add_argument("--max-hold", type=float, default=5)
    args = p.parse_args()
    with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        start = json.loads(db.execute("SELECT value FROM settings WHERE key='campaign_started'").fetchone()[0])
        deadline = json.loads(db.execute("SELECT value FROM settings WHERE key='campaign_deadline'").fetchone()[0])
        end = min(time.time(), deadline)
        result = audit(db, start, end, max_hold=args.max_hold)
    print(json.dumps({"start": start, "end": end, "max_hold_seconds": args.max_hold,
                      "note": "Candidate intervals assume continuous availability; verify missing listings separately.",
                      **result}, indent=2))


if __name__ == "__main__":
    main()

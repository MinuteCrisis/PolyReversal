"""Read-only sensitivity of cash availability to delayed complete-set merges."""
import argparse
import csv
import json
from collections import defaultdict
from math import isfinite


def audit(rows, delays=(0, 30, 120, 900)):
    if any(not isfinite(d) or d < 0 for d in delays):
        raise ValueError("Delays must be finite and nonnegative")
    markets = defaultdict(list)
    for row in rows:
        markets[row["market"]].append(row)
    pairs, skipped = [], []
    for market, events in markets.items():
        closed = [r for r in events if r["event_type"] == "closed"]
        if len(closed) != 1 or closed[0].get("reason") != "pair":
            continue
        fills = [r for r in events if r["event_type"] == "fill"]
        if not fills or any(r.get("action") != "buy" for r in fills):
            skipped.append(market)
            continue
        quantities = defaultdict(float)
        for r in fills:
            quantities[r["side"]] += float(r["quantity"])
        if len(quantities) != 2 or abs(max(quantities.values()) - min(quantities.values())) > 1e-7:
            skipped.append(market)
            continue
        ts = max(float(r["timestamp"]) for r in fills)
        if abs(ts - float(closed[0]["timestamp"])) > 1e-5:
            skipped.append(market)
            continue
        pairs.append({"market": market, "completed_at": ts, "collateral": min(quantities.values())})
    scenarios = []
    for delay in delays:
        # Each complete set is unavailable until its hypothetical merge confirms.
        events = []
        for p in pairs:
            if delay:
                events.extend([(p["completed_at"], p["collateral"]),
                               (p["completed_at"] + delay, -p["collateral"])])
        locked = peak = area = 0.0
        last = None
        for ts, change in sorted(events):
            if last is not None:
                area += locked * (ts - last)
            locked += change
            peak = max(peak, locked)
            last = ts
        scenarios.append({"delay_seconds": delay, "peak_unavailable_collateral": peak,
                          "unavailable_collateral_seconds": area})
    return {"status": "evaluated" if pairs else "insufficient", "pairs": pairs,
            "skipped_incomplete_pairs": skipped, "scenarios": scenarios,
            "limitations": "Fixed recorded fills only. Delays are scenarios, not measured confirmation times. "
                           "No additional trades, merge costs or P&L changes are simulated."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger")
    args = parser.parse_args()
    with open(args.ledger, newline="", encoding="utf-8-sig") as f:
        print(json.dumps(audit(csv.DictReader(f)), indent=2))


if __name__ == "__main__":
    main()

"""Explain recorded candidate outcomes without treating hindsight as a policy."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .sequential_transfer import read_rows


def audit(rows):
    markets = defaultdict(list)
    for r in rows:
        markets[r["market"]].append(r)
    first = []
    later_only = 0
    reasons = Counter()
    for history in markets.values():
        history.sort(key=lambda r: r["ts"])
        r = history[0]
        first.append(r)
        later_only += int(not r["success"] and any(x["success"] for x in history[1:]))
        events = [e["event"] for e in r["execution_audit"]]
        if r["success"]:
            reason = "completed_profitable_pair"
        elif not r["filled"]:
            reason = ("entry_unfilled" if "entry_unfilled" in events else
                      "entry_expired_or_blocked")
        elif r["result"].startswith("unhedged"):
            reason = ("hedge_attempted_without_completion" if "hedge_requested" in events
                      else "hedge_target_not_observed")
        else:
            reason = r["result"]
        reasons[reason] += 1
    by_reason = {}
    for success in (False, True):
        group = [r for r in first if r["success"] == success]
        keys = ("entry_price", "remaining", "hedge_gap", "reference_z_remaining",
                "reference_realized_vol", "first_passage_probability")
        by_reason["success" if success else "failure"] = {
            "markets": len(group), "median_features": {
                k: median(r["features"][k] for r in group) for k in keys} if group else {}}
    return {"markets": len(markets), "candidate_rows": len(rows),
            "first_entry_failure_taxonomy": dict(reasons), "first_entry_groups": by_reason,
            "later_success_after_first_failure": later_only,
            "hindsight_success_markets": sum(any(r["success"] for r in h) for h in markets.values()),
            "warning": "Later successes use future information and are an upper bound on this sampled candidate set."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    result = audit(read_rows(args.cache))
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Evaluate a causal net-return gate on first eligible passage signals."""
import argparse
import json
from pathlib import Path


def evaluate(rows, bins=5, prior=20):
    if bins < 2 or prior < 1:
        raise ValueError("Invalid settings")
    first = {}
    for row in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        first.setdefault(row["market"], row)
    ordered = list(first.values())
    if any(r["available"] <= r["ts"] for r in ordered):
        raise ValueError("Labels must be available after the signal")
    pending = sorted(ordered, key=lambda r: r["available"])
    counts, sums = [0]*bins, [0.0]*bins
    cursor = eligible = selected = losses = 0
    baseline = pnl = 0.0

    def bucket(row):
        p = max(0, min(1, row["features"]["first_passage_probability"]))
        return min(bins-1, int(p*bins))

    for row in ordered:
        while cursor < len(pending) and pending[cursor]["available"] <= row["ts"]:
            past = pending[cursor]
            k = bucket(past)
            counts[k] += 1
            sums[k] += past["pnl"]
            cursor += 1
        if cursor < prior:
            continue
        k = bucket(row)
        mean = sum(sums)/cursor
        estimate = (sums[k]+prior*mean)/(counts[k]+prior)
        eligible += 1
        baseline += row["pnl"]
        if estimate > 0:
            selected += 1
            losses += int(row["pnl"] < 0)
            pnl += row["pnl"]
    return {"markets": len(ordered), "warmup_excluded": len(ordered)-eligible,
            "eligible": eligible, "selected": selected, "selected_losses": losses,
            "policy_pnl": pnl, "baseline_pnl": baseline,
            "policy_per_eligible": pnl/eligible if eligible else None,
            "baseline_per_eligible": baseline/eligible if eligible else None,
            "warning": "Isolated simulated first signals, with abstentions valued at zero. "
                       "No shared capital constraints. Reused data is exploratory."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    rows = [json.loads(s) for s in Path(args.cache).read_text(encoding="utf-8").splitlines() if s]
    result = evaluate(rows)
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

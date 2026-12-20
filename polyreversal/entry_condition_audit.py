"""Compare fixed entry-time conditions on a chronological holdout."""
import argparse
import json
from pathlib import Path


def evaluate(rows):
    first = {}
    for r in sorted(rows, key=lambda r: (r["ts"], r["market"])):
        first.setdefault(r["market"], r)
    ordered = list(first.values())
    periods = sorted({r["start"] for r in ordered})
    if len(periods) < 10:
        return {"status": "insufficient_intervals"}
    cutoff = periods[int(len(periods)*.7)]
    test = [r for r in ordered if r["start"] >= cutoff]
    rules = {
        "baseline": lambda f: True,
        "entry_at_most_015": lambda f: f["entry_price"] <= .15,
        "entry_at_most_018": lambda f: f["entry_price"] <= .18,
        "gap_at_most_020": lambda f: f["hedge_gap"] <= .20,
        "remaining_at_least_060": lambda f: f["remaining"] >= .60,
    }
    results = {}
    for name, rule in rules.items():
        selected = [r for r in test if rule(r["features"])]
        pnl = sum(r["pnl"] for r in selected)
        results[name] = {"selected": len(selected), "losses": sum(r["pnl"] < 0 for r in selected),
                         "pnl": pnl, "per_eligible": pnl/len(test) if test else None}
    return {"status": "evaluated", "cutoff": cutoff, "eligible": len(test), "rules": results,
            "warning": "Fixed gates on first signals only. Abstentions earn zero. "
                       "Isolated simulated P&L excludes shared capital. Reused data is exploratory."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    rows = [json.loads(s) for s in Path(a.cache).read_text(encoding="utf-8").splitlines() if s]
    result = evaluate(rows)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

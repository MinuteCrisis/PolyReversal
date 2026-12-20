"""Offline fitted optimal stopping for the first leg of a reversal trade."""
import argparse
import json
from collections import defaultdict
from pathlib import Path


def stages(rows, seconds=60):
    if seconds <= 0:
        raise ValueError("Stage length must be positive")
    result = defaultdict(dict)
    for row in sorted(rows, key=lambda r: r["ts"]):
        stage = int((row["ts"]-row["start"])//seconds)
        result[row["market"]].setdefault(stage, row)
    return result


def state(row):
    f = row["features"]
    return (int(f["entry_price"]/.05), int(f["hedge_gap"]/.10),
            int(f["hedge_momentum"] > 0))


def fit(rows, prior=20, seconds=60):
    if prior <= 0:
        raise ValueError("Prior must be positive")
    markets = stages(rows, seconds)
    by_stage = defaultdict(list)
    for market, nodes in markets.items():
        for stage, row in nodes.items():
            by_stage[stage].append((market, row))
    future = defaultdict(float)
    table, pooled = {}, {}
    for stage in sorted(by_stage, reverse=True):
        groups = defaultdict(list)
        samples = [(m, r, future[m]) for m, r in by_stage[stage]]
        mean_enter = sum(r["pnl"] for _, r, _ in samples)/len(samples)
        mean_wait = sum(w for _, _, w in samples)/len(samples)
        pooled[stage] = (mean_enter, mean_wait)
        for m, r, w in samples:
            groups[state(r)].append((r["pnl"], w))
        for key, values in groups.items():
            n = len(values)
            enter = (sum(v[0] for v in values)+prior*mean_enter)/(n+prior)
            wait = (sum(v[1] for v in values)+prior*mean_wait)/(n+prior)
            table[(stage, key)] = (enter, wait)
        for m, r, w in samples:
            enter, wait = table[(stage, state(r))]
            future[m] = r["pnl"] if enter > max(wait, 0) else w
    return {"table": table, "pooled": pooled, "seconds": seconds}


def evaluate(rows, policy):
    markets = stages(rows, policy["seconds"])
    baseline = selected = 0.0
    entries = 0
    for nodes in markets.values():
        ordered = sorted(nodes.items())
        baseline += ordered[0][1]["pnl"]
        for stage, row in ordered:
            enter, wait = policy["table"].get((stage, state(row)),
                                               policy["pooled"].get(stage, (0, 0)))
            if enter > max(wait, 0):
                selected += row["pnl"]
                entries += 1
                break
    n = len(markets)
    return {"markets": n, "entries": entries, "baseline_pnl": baseline,
            "policy_pnl": selected, "baseline_per_market": baseline/n if n else None,
            "policy_per_market": selected/n if n else None}


def experiment(rows):
    periods = sorted({r["start"] for r in rows})
    if len(periods) < 20:
        return {"status": "insufficient_intervals"}
    cutoff = periods[int(.7*len(periods))]
    train = [r for r in rows if r["start"] < cutoff and r["available"] <= cutoff]
    test = [r for r in rows if r["start"] >= cutoff]
    if not train or not test:
        return {"status": "insufficient_settled_labels", "cutoff": cutoff}
    policy = fit(train)
    return {"status": "evaluated", "cutoff": cutoff,
            "train_markets": len({r["market"] for r in train}),
            "test": evaluate(test, policy),
            "warning": "Exploratory isolated simulated entries; complete-path selection and "
                       "shared capital constraints limit inference. No live policy changed."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for line in Path(args.cache).read_text(encoding="utf-8").splitlines()
            if line.strip()]
    result = experiment(rows)
    Path(args.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

"""Compare fixed pair locking with a causal settlement-value hedge rule."""
import argparse
import json
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .stopping_dp import trajectories, net_price
from .models import opposite


def state(snapshot, side):
    book = snapshot.book(side)
    if not book.asks or not book.bids:
        return None
    mid = (book.asks[0].price+book.bids[0].price)/2
    return (min(4, max(0, int((snapshot.end-snapshot.ts)//180))),
            min(9, max(0, int(mid*10)))), mid


def fit(paths):
    """Estimate midpoint calibration residuals, giving each market equal weight."""
    cells = defaultdict(lambda: [0.0, 0.0])
    total = weight = 0.0
    for path in paths:
        values = {}
        for snapshot, side, _ in path["nodes"]:
            feature = state(snapshot, side)
            if feature is not None:
                key, mid = feature
                values.setdefault(key, path["terminal"]-mid)
        if not values:
            continue
        w = 1/len(values)
        for key, residual in values.items():
            cells[key][0] += w*residual
            cells[key][1] += w
            total += w*residual
            weight += w
    return dict(cells), total/weight if weight else 0.0


def probability(snapshot, side, fitted, prior=30):
    if prior <= 0:
        raise ValueError("prior must be positive")
    feature = state(snapshot, side)
    if feature is None:
        return None
    key, mid = feature
    cells, mean = fitted
    residual, n = cells.get(key, (0, 0))
    return min(1, max(0, mid+(residual+prior*mean)/(n+prior)))


def result(path, fitted, mode, target=.97, margin=.02):
    """An attempted hedge uses the next observation's execution reward."""
    if mode not in ("fixed", "value"):
        raise ValueError("Unknown hedge mode")
    for snapshot, side, actions in path["nodes"]:
        other = snapshot.book(opposite(side))
        if not other.asks or "hedge" not in actions:
            continue
        quoted = net_price(other.asks[0].price, snapshot.fee_rate, True)
        if path["cost"]+quoted > target:
            continue
        if mode == "value":
            p = probability(snapshot, side, fitted)
            if p is None or 1-p < quoted+margin:
                continue
        reward = actions["hedge"]
        if reward is not None and path["cost"]+1-reward <= target+1e-9:
            return reward-path["cost"], True
    return path["terminal"]-path["cost"], False


def opportunity_audit(paths, fitted, target=.97, margin=.02):
    """Evaluate forecasts at the first quoted eligible hedge on each path."""
    count = observed = executed = vetoed = 0
    squared_error = estimated = actual = veto_delta = 0.0
    for path in paths:
        for snapshot, side, actions in path["nodes"]:
            other = snapshot.book(opposite(side))
            if not other.asks or "hedge" not in actions:
                continue
            quoted = net_price(other.asks[0].price, snapshot.fee_rate, True)
            if path["cost"]+quoted > target:
                continue
            count += 1
            p = probability(snapshot, side, fitted)
            if p is not None:
                observed += 1
                squared_error += (p-path["terminal"])**2
                estimated += 1-p-quoted
                actual += 1-path["terminal"]-quoted
                if 1-p < quoted+margin:
                    vetoed += 1
                    reward = actions["hedge"]
                    if reward is not None and path["cost"]+1-reward <= target+1e-9:
                        executed += 1
                        veto_delta += path["terminal"]-reward
            break
    return {"quoted_opportunities": count, "forecasts": observed,
            "brier": squared_error/observed if observed else None,
            "mean_estimated_hedge_gain_vs_hold": estimated/observed if observed else None,
            "mean_realized_quoted_gain_vs_hold": actual/observed if observed else None,
            "vetoes": vetoed, "vetoed_executable_first_quotes": executed,
            "veto_realized_delta_vs_hedging_at_next_observation": veto_delta,
            "warning": "First quoted opportunity only. Quoted gains ignore latency; "
                       "veto delta assumes the first quote is the only decision."}


def evaluate(paths):
    periods = sorted({int(p["ts"])//900 for p in paths})
    if len(periods) < 10:
        return {"status": "insufficient_intervals", "paths": len(paths)}
    cutoff = periods[int(.7*len(periods))]*900
    train = [p for p in paths if p["ts"] < cutoff and p["available"] <= cutoff]
    test = [p for p in paths if p["ts"] >= cutoff]
    if not train or not test:
        return {"status": "insufficient_settled_paths"}
    fitted = fit(train)
    results = {}
    for mode in ("fixed", "value", "hold"):
        pnl = 0.0
        hedges = 0
        for path in test:
            value, hedged = ((path["terminal"]-path["cost"], False) if mode == "hold"
                             else result(path, fitted, mode))
            pnl += value
            hedges += hedged
        results[mode] = {"pnl_per_share_sum": pnl, "hedges": hedges,
                         "mean_per_share": pnl/len(test)}
    return {"status": "evaluated", "cutoff": cutoff, "train": len(train),
            "test": len(test), "policies": results,
            "first_hedge_audit": opportunity_audit(test, fitted),
            "warning": "Isolated fixed-size entries, 30-second decisions and sampled fills. "
                       "Reused data is exploratory. No shared capital or live execution."}


def run(path, hours=24, max_gap=15):
    if hours <= 0 or max_gap <= 0:
        raise ValueError("hours and max_gap must be positive")
    now = time.time()
    paths = []
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IS NOT NULL AND m.resolved_at<=?
            AND json_extract(m.payload,'$.start')>=? ORDER BY s.market,s.ts""",
            (now, now-hours*3600))
        for _, group in groupby(rows, lambda r: r[0]):
            group = list(group)
            path = trajectories([Snapshot.parse(json.loads(r[1])) for r in group],
                                group[0][2], group[0][3], max_gap=max_gap)
            if path:
                paths.append(path)
    return evaluate(paths)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=24)
    p.add_argument("--max-gap", type=float, default=15)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.hours, a.max_gap)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

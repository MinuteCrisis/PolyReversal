"""Research a rolling, as-of cross-asset lead/lag graph on recorded references."""
import argparse
import bisect
import json
import math
import sqlite3
from collections import defaultdict
from pathlib import Path

import numpy as np


class Graph:
    def __init__(self, ticks, window=7200, step=15):
        self.series = defaultdict(list)
        for coin, ts, price in ticks:
            if price > 0:
                self.series[coin].append((ts, price))
        self.series = {c: sorted(v) for c, v in self.series.items()}
        self.window, self.step, self.cache = window, step, {}

    def price(self, coin, ts):
        values = self.series.get(coin, [])
        i = bisect.bisect_right(values, (ts, float("inf")))-1
        return values[i][1] if i >= 0 and ts-values[i][0] <= 5 else None

    def ret(self, coin, ts, step):
        a, b = self.price(coin, ts-step), self.price(coin, ts)
        return math.log(b/a) if a and b else None

    def edges(self, target, ts):
        # Fit only on intervals ending at or before this 15-minute boundary.
        cutoff = int(ts)//900*900
        key = target, cutoff
        if key in self.cache:
            return self.cache[key]
        result = []
        for leader in self.series:
            if leader == target:
                continue
            for lag in (self.step, 2*self.step, 4*self.step):
                pairs = []
                for t in range(cutoff-self.window+self.step+lag, cutoff+1, self.step):
                    x, y = self.ret(leader, t-lag, self.step), self.ret(target, t, self.step)
                    if x is not None and y is not None:
                        pairs.append((x, y))
                if len(pairs) < 30:
                    continue
                x, y = np.asarray(pairs).T
                x, y = x-x.mean(), y-y.mean()
                denom = float(np.linalg.norm(x)*np.linalg.norm(y))
                corr = float(x@y/denom) if denom else 0.0
                result.append((abs(corr)*len(x)/(len(x)+30), corr, leader, lag))
        # One lag per leader prevents repeated correlated votes.
        best = {}
        for strength, corr, leader, lag in sorted(result, reverse=True):
            best.setdefault(leader, (strength, corr, leader, lag))
        self.cache[key] = list(best.values())
        return self.cache[key]

    def features(self, coin, ts, up):
        votes = []
        for strength, corr, leader, lag in self.edges(coin, ts):
            r = self.ret(leader, ts-(lag-self.step), self.step)
            if r is not None:
                votes.append((strength, corr, r))
        weight = sum(v[0] for v in votes)
        predicted = sum(w*c*r for w,c,r in votes)/weight if weight else 0
        return [predicted*(1 if up else -1), weight/max(1,len(votes)), len(votes)/max(1,len(self.series)-1)]


def logistic(train, test, penalty=1):
    x = np.asarray([a for a,_ in train], dtype=float)
    y = np.asarray([b for _,b in train], dtype=float)
    z = np.asarray(test, dtype=float)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < 1e-10] = 1
    x = np.column_stack((np.ones(len(x)), (x-mean)/scale))
    z = np.column_stack((np.ones(len(z)), (z-mean)/scale))
    w = np.zeros(x.shape[1])
    for _ in range(500):
        p = 1/(1+np.exp(-np.clip(x@w, -30, 30)))
        grad = x.T@(p-y)/len(y)
        grad[1:] += penalty*w[1:]/len(y)
        w -= .1*grad
    return 1/(1+np.exp(-np.clip(z@w, -30, 30)))


def evaluate(rows, graph):
    first = {}
    for r in sorted(rows, key=lambda r: r["ts"]):
        first.setdefault(r["market"], r)
    rows = list(first.values())
    starts = sorted({r["start"] for r in rows})
    if len(starts) < 10:
        return {"status": "insufficient_intervals"}
    cutoff = starts[int(.7*len(starts))]
    train = [r for r in rows if r["available"] <= cutoff and r["ts"] < cutoff]
    test = [r for r in rows if r["ts"] >= cutoff]
    if len(train) < 10 or not test or len({r["success"] for r in train}) < 2:
        return {"status": "insufficient_labels"}
    keys = ("entry_price", "remaining", "spread", "hedge_gap", "hedge_momentum",
            "reference_z_remaining", "first_passage_probability", "other_return_15",
            "other_return_60", "other_breadth_30", "other_dispersion_30", "btc_return_30")
    def vector(r, use_graph):
        f = r["features"]
        v = [f.get(k, 0) for k in keys]
        return v + (graph.features(r["coin"], r["ts"], bool(f["side_up"])) if use_graph else [])
    results = {}
    for name, enabled in (("fixed_cross", False), ("lead_lag", True)):
        probs = logistic([(vector(r, enabled), int(r["success"])) for r in train],
                         [vector(r, enabled) for r in test])
        selected = [r for p,r in zip(probs,test) if p >= .5]
        results[name] = {"brier": sum((p-int(r["success"]))**2 for p,r in zip(probs,test))/len(test),
                         "selected_at_half": len(selected),
                         "net_per_eligible_at_half": sum(r["pnl"] for r in selected)/len(test)}
    return {"status": "evaluated", "train": len(train), "test": len(test),
            "cutoff": cutoff, "metrics": results,
            "warning": "Exploratory single holdout, simulated labels; lower Brier is better. "
                       "Reference source must match across assets."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--cache", required=True)
    p.add_argument("--source", default="binance_spot")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        graph = Graph(db.execute("SELECT coin,ts,price FROM reference_prices WHERE source=? ORDER BY ts",
                                 (a.source,)))
    rows = [json.loads(line) for line in Path(a.cache).read_text(encoding="utf-8").splitlines() if line]
    result = evaluate(rows, graph)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

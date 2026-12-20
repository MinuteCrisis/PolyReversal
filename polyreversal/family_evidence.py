"""Supplemental family-wise uncertainty audit for frozen shadow policies."""
import argparse
import json
import random
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from . import prearmed_forward, prearmed_budget_forward, prearmed_sell_stop_forward  # Register candidates.
from .daily_budget_shadow import identity
from .forward_gate import DAY, attributed
from .shadow_forward import CANDIDATES, config_from, gate_hash, replay


def interval(values, alpha, block=3, iterations=10000, seed=23):
    if not 0 < alpha < 1 or block < 1 or iterations < 100:
        raise ValueError("Invalid bootstrap settings")
    if len(values) < 2*block:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(iterations):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n-block+1)
            sample.extend(values[start:start+block])
        means.append(sum(sample[:n])/n)
    means.sort()
    return [means[int(alpha/2*(iterations-1))],
            means[int((1-alpha/2)*(iterations-1))]]


def summarize(values, delta, family_size):
    if family_size < 1 or len(values) != len(delta):
        raise ValueError("Invalid family or daily series")
    # Two endpoints per candidate, with a Bonferroni adjustment.
    alpha = .05/(2*family_size)
    pnl_ci, delta_ci = interval(values, alpha), interval(delta, alpha)
    return {"days": len(values), "family_size": family_size, "per_interval_alpha": alpha,
            "mean_daily_pnl": sum(values)/len(values) if values else None,
            "pnl_interval": pnl_ci, "improvement_interval": delta_ci,
            "positive_lower_bounds": bool(pnl_ci and delta_ci and pnl_ci[0] > 0 and delta_ci[0] > 0)}


def run(path, manifests, family_size, now=None):
    now = time.time() if now is None else now
    if family_size < len(manifests) or not manifests:
        raise ValueError("Family size must cover every supplied manifest")
    results = []
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        config = config_from(db)
        for manifest in manifests:
            name = manifest["candidate"]
            start, end = manifest["start"], manifest["end"]
            if (name not in CANDIDATES or manifest.get("gate_hash") != gate_hash()
                    or manifest.get("signature") != identity(config, CANDIDATES[name][1])
                    or manifest["days"] < 30 or end-start != manifest["days"]*DAY
                    or start % DAY or start <= manifest["frozen_at"]):
                results.append({"candidate": name, "status": "invalidated"})
                continue
            if now < end:
                results.append({"candidate": name, "status": "collecting"})
                continue
            models = replay(db, config, name, start, end, now)
            candidate, count, pending, invalid = attributed(models, "candidate", start, end)
            control, _, cp, ci = attributed(models, "control", start, end)
            if pending or invalid or cp or ci or not count:
                results.append({"candidate": name, "status": "incomplete_records"})
                continue
            days = range(int(start//DAY), int(end//DAY))
            values = [candidate[d] for d in days]
            delta = [candidate[d]-control[d] for d in days]
            results.append({"candidate": name, "status": "evaluated",
                            **summarize(values, delta, family_size)})
    return {"results": results, "warning": "Supplemental approximate bootstrap only. "
            "Family size must include all compared candidates. Coverage, execution and "
            "operator checks remain separate. Repeated inspection can invalidate inference."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--manifest", action="append", required=True)
    p.add_argument("--family-size", type=int, required=True)
    a = p.parse_args()
    manifests = [json.loads(Path(p).read_text(encoding="utf-8")) for p in a.manifest]
    print(json.dumps(run(a.db, manifests, a.family_size), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

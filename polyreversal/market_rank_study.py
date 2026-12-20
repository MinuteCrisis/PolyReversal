"""Compare causal cross-market entry rankings under shared paper capital."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from itertools import groupby
from pathlib import Path
from unittest.mock import patch

from .features import score as base_score
from .fixed_portfolio_eval import evaluate
from .indexed_portfolio_eval import index_snapshots
from .models import fee, max_buy_price, opposite
from .prearmed_hedge_simulator import PrearmedHedgeSimulator


def priority(snapshot, config):
    choices = [(snapshot.book(side).asks[0].price, side) for side in ("UP", "DOWN")
               if snapshot.book(side).asks and snapshot.book(side).asks[0].price <= config.entry]
    if not choices or snapshot.end-snapshot.ts < config.min_remaining:
        return None
    price, side = min(choices)
    other = snapshot.book(opposite(side))
    if not other.asks:
        return None
    entry_cost = price+fee(1, price, snapshot.fee_rate)
    hedge_limit = max_buy_price(config.pair_target-entry_cost, snapshot.fee_rate)
    gap = other.asks[0].price-hedge_limit
    depth = min(sum(l.size for l in snapshot.book(side).asks[:3]),
                sum(l.size for l in other.asks[:3]))
    return (gap, -depth, price, snapshot.market), side


def allowed(snapshots, config, top, max_age=5):
    if top < 1 or max_age <= 0:
        raise ValueError("Invalid ranking settings")
    latest, decisions = {}, set()
    for ts, group in groupby(sorted(snapshots, key=lambda s: (s.ts, s.market)), key=lambda s: s.ts):
        current = list(group)
        for s in current:
            latest[s.market] = s
        latest = {m: s for m, s in latest.items() if ts-s.ts <= max_age}
        for start in {s.start for s in current}:
            candidates = []
            for s in latest.values():
                if s.start == start:
                    rank = priority(s, config)
                    if rank is not None:
                        candidates.append((rank[0], s.market, rank[1]))
            winners = {(market, side) for _, market, side in sorted(candidates)[:top]}
            decisions.update((s.market, ts, side) for s in current
                             for market, side in winners if s.market == market)
    return decisions


def factory(top):
    class RankedReplay(PrearmedHedgeSimulator):
        def run(self, snapshots, *args, **kwargs):
            snapshots = list(snapshots)
            permitted = allowed(snapshots, self.c, top)

            def gate(history, side, prior):
                s = history[-1]
                if (s.market, s.ts, side) not in permitted:
                    return -1, {}
                return base_score(history, side, prior)

            # This command runs in a separate process. Frozen code is unchanged.
            with patch("polyreversal.prearmed_hedge_simulator.score", gate):
                return super().run(snapshots, *args, **kwargs)
    return RankedReplay


def run(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        index_snapshots(db)
        now = time.time()
        results = {}
        for name, sim in (("baseline", PrearmedHedgeSimulator), ("top1", factory(1)),
                          ("top2", factory(2))):
            results[name] = evaluate(db, now, ["study"], ["base", "conservative"],
                simulator_factory=sim, preset_options={"study": {"controller": "drawdown"}},
                fee_scenario="current_category")
    return {"policies": results, "warning": "Exploratory ranking by opposite-side price gap "
            "and depth using only recent observed quotes. Ranking ignores existing positions "
            "and resets at hourly replay boundaries. Shared capital and execution stresses "
            "are simulated. Reused history cannot establish an edge."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"output": a.output}))


if __name__ == "__main__":
    main()

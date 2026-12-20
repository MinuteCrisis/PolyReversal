from dataclasses import replace
from itertools import product
from collections import defaultdict
from random import Random
from .simulator import Config, Simulator


def split(rows):
    starts = sorted({s.start for s in rows})
    if len(starts) < 5:
        raise ValueError("At least five distinct market intervals required for chronological split")
    a, b = int(len(starts)*.6), int(len(starts)*.8)
    return ([s for s in rows if s.start < starts[a]],
            [s for s in rows if starts[a] <= s.start < starts[b]],
            [s for s in rows if s.start >= starts[b]])


def ruin_estimate(daily, balance=25, runs=2000, days=30):
    """Illustrative IID daily bootstrap; ignores intraday ruin and regime changes."""
    values = list(daily.values())
    if not values:
        return None
    rng = Random(42)
    ruined = 0
    for _ in range(runs):
        capital = balance
        for _ in range(days):
            capital += rng.choice(values)
            if capital <= 0:
                ruined += 1
                break
    return ruined/runs


def optimize(rows, outcomes, base=Config(), extended=False):
    train, validation, test = split(rows)
    candidates = []
    variants = list(product((base.max_wait,), (base.exit_policy,), (base.min_score,), (base.stop_bid,)))
    if extended:
        variants = list(product((180, 300, 480), ("hold", "sell", "hedge"), (0, .6, .75), (.03, .10)))
    for entry, target, remaining in product((.10,.15,.20,.25,.30,.35,.40),
                                             (.40,.50,.60,.70,.80,.90,.95), (180,300,480,600)):
        if entry >= target:
            continue
        for wait, policy, threshold, stop in variants:
            c = replace(base, entry=entry, pair_target=target, min_remaining=remaining,
                        max_wait=wait, exit_policy=policy, min_score=threshold, stop_bid=stop)
            r = Simulator(c).run(train, outcomes)
            if r["trades"]:
                candidates.append((r["net_profit"], c))
    candidates.sort(key=lambda x: x[0], reverse=True)
    # Select on validation among a small training shortlist. Test remains untouched.
    finalists = [(Simulator(c).run(validation, outcomes)["net_profit"], c) for _, c in candidates[:10]]
    if not finalists:
        return {"status": "No training trades"}
    finalists.sort(key=lambda x: x[0], reverse=True)
    _, chosen = finalists[0]
    result = Simulator(chosen).run(test, outcomes)
    result["risk_of_ruin_30d_iid"] = ruin_estimate(result["daily"], chosen.balance)
    from dataclasses import asdict
    return {"config": asdict(chosen), "train_intervals": len({s.start for s in train}),
            "validation_intervals": len({s.start for s in validation}),
            "test_intervals": len({s.start for s in test}),
            "validation_profit": finalists[0][0], "test": result,
            "warning": "Bootstrap assumes independent active days; test results may be unreliable with small samples."}


def demo():
    from .models import Snapshot
    rows, outcomes = [], {}
    for i in range(12):
        start = 1700000000 + i*900
        market = f"synthetic-{i}"
        outcomes[market] = "DOWN" if i % 3 else "UP"
        for t in range(0, 900, 10):
            up = .19 if 20 <= t < 100 else (.72 if t >= 200 and i % 3 else .45)
            down = .19 if t >= 200 and i % 3 else 1-up+.01
            def book(ask):
                return {"asks": [{"price": ask, "size": 50}],
                        "bids": [{"price": max(.01, ask-.02), "size": 50}]}
            rows.append(Snapshot.parse(dict(market=market, coin="SYNTHETIC", ts=start+t,
                                            start=start, end=start+900, fee_rate=.01,
                                            up=book(up), down=book(down))))
    return rows, outcomes

"""Compare hierarchical exit policies on chronological simulated first-leg paths."""
import argparse
import json
import random
import sqlite3
from contextlib import closing
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from . import stopping_dp as base
from .models import Snapshot


def extra_state(snapshot, side, mode):
    if mode == "reference":
        if not snapshot.underlying or not snapshot.opening:
            return "missing"
        distance = snapshot.underlying/snapshot.opening-1
        if side == "DOWN":
            distance = -distance
        return "above" if distance > .0005 else "below" if distance < -.0005 else "near"
    if mode == "imbalance":
        book = snapshot.book(side)
        bid = sum(level.size for level in book.bids[:3])
        ask = sum(level.size for level in book.asks[:3])
        if not bid+ask:
            return "missing"
        ratio = bid/(bid+ask)
        return "bid_heavy" if ratio > .6 else "ask_heavy" if ratio < .4 else "balanced"
    raise ValueError("Unknown state feature")


def action_values(snapshot, side, mode, table, parent, global_values):
    key = base.state(snapshot, side, .1)
    fallback = parent.get(key, global_values.get(key[0], {}))
    return table.get((key, extra_state(snapshot, side, mode)), fallback)


def allowed_values(values, executable):
    return {a: v for a, v in values.items() if a in ("wait", "hold") or a in executable}


def fit(paths, mode, prior=20):
    if prior <= 0 or mode not in ("reference", "imbalance"):
        raise ValueError("Invalid settings")
    parent, globals_ = base.fit(paths, prior=prior)
    table = {}
    for time_bin in range(30):
        samples = defaultdict(lambda: defaultdict(list))
        for path in paths:
            nodes = path["nodes"]
            for i, (s, side, executable) in enumerate(nodes):
                key = base.state(s, side, .1)
                if key[0] != time_bin:
                    continue
                values = {"hold": path["terminal"]}
                if i+1 < len(nodes):
                    nxt, ns, actions = nodes[i+1]
                    future = allowed_values(action_values(nxt, ns, mode, table, parent, globals_), actions)
                    values["wait"] = max(future.values(), default=path["terminal"])
                else:
                    values["wait"] = path["terminal"]
                for action, reward in executable.items():
                    values[action] = values["wait"] if reward is None else reward
                for action, value in values.items():
                    samples[(key, extra_state(s, side, mode))][action].append(value)
        for (key, extra), actions in samples.items():
            fallback = parent.get(key, globals_.get(key[0], {}))
            table[(key, extra)] = {
                a: (sum(v)+prior*fallback.get(a, sum(v)/len(v)))/(len(v)+prior)
                for a,v in actions.items()}
    return table, parent, globals_


def path_result(path, choose):
    reward, taken = path["terminal"], None
    for s, side, executable in path["nodes"]:
        values = allowed_values(choose(s, side), executable)
        action = max(values, key=values.get) if values else "wait"
        if action == "hold":
            taken = action
            break
        if action in executable and executable[action] is not None:
            reward, taken = executable[action], action
            break
    return reward-path["cost"], taken


def replay(paths, choose):
    pnl = hold = 0.0
    actions = defaultdict(int)
    for path in paths:
        value, action = path_result(path, choose)
        if action:
            actions[action] += 1
        pnl += value
        hold += path["terminal"]-path["cost"]
    return {"paths": len(paths), "pnl_per_share_sum": pnl, "hold_per_share_sum": hold,
            "actions": dict(actions)}


def paired_blocks(paths, choose, draws=1000):
    """Descriptive four-hour block bootstrap of policy minus hold per path."""
    blocks = defaultdict(list)
    for path in paths:
        value, _ = path_result(path, choose)
        blocks[int(path["ts"]//14400)].append(value-(path["terminal"]-path["cost"]))
    groups = [(sum(v), len(v)) for v in blocks.values()]
    n = sum(count for _, count in groups)
    mean = sum(value for value, _ in groups)/n if n else None
    if len(groups) < 2:
        return {"blocks": len(groups), "mean_delta": mean, "interval": None}
    rng = random.Random(42)
    samples = []
    for _ in range(draws):
        sampled = rng.choices(groups, k=len(groups))
        samples.append(sum(v for v, _ in sampled)/sum(n for _, n in sampled))
    samples.sort()
    return {"blocks": len(groups), "mean_delta": mean,
            "interval": [samples[int(.025*(draws-1))], samples[int(.975*(draws-1))]]}


def evaluate(paths):
    periods = sorted({int(p["ts"])//900*900 for p in paths})
    if len(periods) < 10:
        return {"status": "insufficient_intervals", "paths": len(paths)}
    cutoff = periods[int(.7*len(periods))]
    train = [p for p in paths if p["ts"] < cutoff and p["available"] <= cutoff]
    test = [p for p in paths if p["ts"] >= cutoff]
    if not train or not test:
        return {"status": "insufficient_settled_paths", "cutoff": cutoff}
    parent, globals_ = base.fit(train)
    choose_base = lambda s, side: parent.get(
        base.state(s, side, .1), globals_.get(base.state(s, side, .1)[0], {}))
    results = {"base_dp": replay(test, choose_base)}
    deltas = {"base_dp": paired_blocks(test, choose_base)}
    for mode in ("reference", "imbalance"):
        table, parent, globals_ = fit(train, mode)
        choose = lambda s, side: action_values(s, side, mode, table, parent, globals_)
        results[mode] = replay(test, choose)
        deltas[mode] = paired_blocks(test, choose)
    return {"status": "evaluated", "cutoff": cutoff, "train": len(train), "test": len(test),
            "policies": results, "paired_delta_vs_hold": deltas, "warning": "Exploratory isolated fixed-size exits. "
            "Reference availability, sampled fills and path exclusions limit inference. "
            "No shared capital constraints or live policy changes."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--max-gap", type=float, default=15)
    a = p.parse_args()
    if a.max_gap <= 0:
        p.error("max-gap must be positive")
    paths = []
    with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IS NOT NULL AND m.resolved_at IS NOT NULL
            ORDER BY s.market,s.ts""")
        for _, group in groupby(rows, lambda r: r[0]):
            group = list(group)
            path = base.trajectories([Snapshot.parse(json.loads(r[1])) for r in group],
                                     group[0][2], group[0][3], max_gap=a.max_gap)
            if path:
                paths.append(path)
    result = evaluate(paths)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

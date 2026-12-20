"""Finite-horizon fitted stopping policy for an already acquired first leg."""
import argparse
import json
import sqlite3
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from .models import Snapshot, fee, opposite


def net_price(price, rate, buy):
    charge = fee(1, price, rate)
    return price+charge if buy else price-charge


def state(s, side, width):
    other = s.book(opposite(side))
    own = s.book(side)
    ask = other.asks[0].price if other.asks else 1
    bid = own.bids[0].price if own.bids else 0
    return (int((s.end-s.ts)//30), int(ask/width), int(bid/width))


def trajectories(history, outcome, available, latency=1, quantity=5, max_gap=15):
    """First entry at a later executable observation, then causal decision nodes."""
    from .simulator import Config
    c = Config()
    for i, signal in enumerate(history):
        if signal.end-signal.ts < c.min_remaining:
            break
        choices = [(signal.book(k).asks[0].price, k) for k in ("UP", "DOWN")
                   if signal.book(k).asks and signal.book(k).asks[0].price <= c.entry]
        if not choices:
            continue
        limit, side = min(choices)
        j = next((j for j in range(i+1, len(history)) if history[j].ts >= signal.ts+latency), None)
        if j is None:
            return None
        fill = history[j]
        book = fill.book(side)
        if not book.asks or book.asks[0].price > limit or book.asks[0].size < quantity:
            return None
        tail = history[j:]
        if max([fill.end-tail[-1].ts]+[b.ts-a.ts for a,b in zip(tail, tail[1:])]) > max_gap:
            return None
        cost = net_price(book.asks[0].price, fill.fee_rate, True)
        nodes = []
        # Fixed 30-second decision intervals ensure strict backward time order.
        cursor = j+1
        for boundary in range(int(fill.ts)//30*30+30, int(fill.end), 30):
            k = next((k for k in range(cursor, len(history)) if history[k].ts >= boundary), None)
            if k is None:
                break
            s = history[k]
            if s.end != fill.end:
                break
            if nodes and state(s, side, .1)[0] >= state(nodes[-1][0], side, .1)[0]:
                continue
            execution = next((x for x in history[k+1:] if x.ts >= s.ts+latency), None)
            rewards = {}
            if s.book(opposite(side)).asks:
                rewards["hedge"] = None
            if s.book(side).bids:
                rewards["sell"] = None
            if execution is not None and execution.ts < s.end and execution.ts-s.ts <= max_gap:
                hedge = execution.book(opposite(side)).asks
                sell = execution.book(side).bids
                if (hedge and s.book(opposite(side)).asks and hedge[0].size >= quantity
                        and hedge[0].price <= s.book(opposite(side)).asks[0].price):
                    rewards["hedge"] = 1-net_price(hedge[0].price, execution.fee_rate, True)
                if (sell and s.book(side).bids and sell[0].size >= quantity
                        and sell[0].price >= s.book(side).bids[0].price):
                    rewards["sell"] = net_price(sell[0].price, execution.fee_rate, False)
            nodes.append((s, side, rewards))
            cursor = k+1
        return {"market": signal.market, "ts": signal.ts, "available": max(fill.end+60, available),
                "cost": cost, "terminal": float(side == outcome), "nodes": nodes}
    return None


def fit(paths, width=.1, prior=10):
    """Backward fitted Q values with shrinkage to the time-bucket action mean."""
    if not 0 < width <= 1 or prior <= 0:
        raise ValueError("Invalid discretization")
    table, global_values = {}, {}
    for time_bin in range(30):
        samples = defaultdict(lambda: defaultdict(list))
        pooled = defaultdict(list)
        for path in paths:
            nodes = path["nodes"]
            for i, (s, side, rewards) in enumerate(nodes):
                key = state(s, side, width)
                if key[0] != time_bin:
                    continue
                values = dict(rewards)
                values["hold"] = path["terminal"]
                if i+1 < len(nodes):
                    nxt, ns, _ = nodes[i+1]
                    values["wait"] = policy_value(table, global_values, state(nxt, ns, width))
                    for action in ("hedge", "sell"):
                        if action in values and values[action] is None:
                            values[action] = values["wait"]
                else:
                    values["wait"] = path["terminal"]
                    for action in ("hedge", "sell"):
                        if action in values and values[action] is None:
                            values[action] = path["terminal"]
                for action, value in values.items():
                    samples[key][action].append(value)
                    pooled[action].append(value)
        means = {a: sum(v)/len(v) for a,v in pooled.items()}
        global_values[time_bin] = means
        for key, actions in samples.items():
            table[key] = {a: (sum(v)+prior*means[a])/(len(v)+prior)
                          for a,v in actions.items()}
    return table, global_values


def policy_value(table, global_values, key):
    values = table.get(key, global_values.get(key[0], {}))
    return max(values.values(), default=0)


def evaluate(train, test):
    table, globals_ = fit(train)
    pnl = baseline = 0
    actions = defaultdict(int)
    for path in test:
        reward = path["terminal"]
        for s, side, executable in path["nodes"]:
            values = table.get(state(s, side, .1), globals_.get(state(s, side, .1)[0], {}))
            permitted = {a:v for a,v in values.items() if a in ("wait", "hold") or a in executable}
            action = max(permitted, key=permitted.get) if permitted else "wait"
            if action == "hold":
                actions[action] += 1
                break
            if action in executable and executable[action] is not None:
                reward = executable[action]
                actions[action] += 1
                break
        pnl += reward-path["cost"]
        baseline += path["terminal"]-path["cost"]
    return {"train": len(train), "test": len(test), "adaptive_pnl_per_share": pnl,
            "hold_pnl_per_share": baseline, "actions": dict(actions),
            "warning": "Isolated fixed-size entries; simulated top-level fills, no portfolio constraints."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--max-gap", type=float, default=15)
    a = p.parse_args()
    paths = []
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        rows = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IS NOT NULL AND m.resolved_at IS NOT NULL
            ORDER BY s.market,s.ts""")
        for _, group in groupby(rows, lambda r:r[0]):
            group = list(group)
            path = trajectories([Snapshot.parse(json.loads(r[1])) for r in group],
                                group[0][2], group[0][3], max_gap=a.max_gap)
            if path:
                paths.append(path)
    paths.sort(key=lambda r:r["ts"])
    if len(paths) < 10:
        result = {"status": "insufficient_paths", "paths": len(paths)}
    else:
        cutoff = paths[int(.7*len(paths))]["ts"]
        train = [r for r in paths if r["available"] <= cutoff]
        test = [r for r in paths if r["ts"] >= cutoff]
        result = {"cutoff": cutoff, **evaluate(train, test)}
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

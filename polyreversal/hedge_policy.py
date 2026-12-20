"""Causal comparison of hedge targets and exit policies on isolated signals."""
import argparse
import json
import sqlite3
from collections import defaultdict
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .simulator import Config, Simulator


def configs():
    base = Config()
    return {"base": base, "target90": replace(base, pair_target=.9),
            "target95": replace(base, pair_target=.95),
            "sell180": replace(base, exit_policy="sell", max_wait=180),
            "hedge180": replace(base, exit_policy="hedge", max_wait=180)}


def replay(history, outcome, available, max_gap=15):
    base = Config()
    i = next((i for i, s in enumerate(history)
              if s.end-s.ts >= base.min_remaining and any(
                  s.book(side).asks and s.book(side).asks[0].price <= base.entry
                  for side in ("UP", "DOWN"))), None)
    if i is None or outcome not in ("UP", "DOWN"):
        return None
    tail = history[i:]
    if max([tail[0].end-tail[-1].ts]+[b.ts-a.ts for a,b in zip(tail, tail[1:])]) > max_gap:
        return None
    pnl = {}
    for name, config in configs().items():
        s = tail[0]
        result = Simulator(config).run(tail, {s.market: outcome},
            as_of=max(s.end+config.settlement_delay, available), resolution_times={s.market: available},
            audit=True)
        # Count only the first entry attempt, including an unfilled attempt.
        trade = next((t for t in result["trade_details"] if t["timeline"][0]["ts"] == s.ts), None)
        pnl[name] = trade["pnl"] if trade else 0.0
    return {"market": tail[0].market, "coin": tail[0].coin, "ts": tail[0].ts,
            "available": max(tail[0].end+base.settlement_delay, available), "pnl": pnl}


def evaluate(records, prior=20):
    if prior <= 0:
        raise ValueError("prior must be positive")
    rows = sorted(records, key=lambda r: (r["ts"], r["market"]))
    settled = sorted(rows, key=lambda r: r["available"])
    names = list(configs())
    totals = dict.fromkeys(names, 0.0)
    local = defaultdict(lambda: dict.fromkeys(names, 0.0))
    counts = defaultdict(int)
    n = cursor = 0
    selected = 0.0
    choices = defaultdict(int)
    for r in rows:
        while cursor < len(settled) and settled[cursor]["available"] <= r["ts"]:
            p = settled[cursor]
            if p["ts"] >= r["ts"]:
                raise ValueError("Availability must follow signal")
            for k in names:
                totals[k] += p["pnl"][k]
                local[p["coin"]][k] += p["pnl"][k]
            counts[p["coin"]] += 1
            n += 1
            cursor += 1
        coin = r["coin"]
        # Shrink per-coin advantages toward the global advantage.
        def advantage(k):
            return ((local[coin][k]-local[coin]["base"]) +
                    prior*(totals[k]-totals["base"])/max(1,n))/(counts[coin]+prior)
        choice = max(names, key=advantage) if n >= prior else "base"
        choices[choice] += 1
        selected += r["pnl"][choice]
    fixed = {k: sum(r["pnl"][k] for r in rows) for k in names}
    return {"signals": len(rows), "adaptive_pnl": selected, "fixed_pnl": fixed,
            "choices": dict(choices), "warning": "Isolated simulated signals; complete-path selection "
            "and capital competition limit inference. No running policy is changed."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--max-gap", type=float, default=15)
    a = p.parse_args()
    records = []
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE m.outcome IS NOT NULL
            AND m.resolved_at IS NOT NULL ORDER BY s.market,s.ts""")
        for _, group in groupby(rows, key=lambda r: r[0]):
            group = list(group)
            record = replay([Snapshot.parse(json.loads(r[1])) for r in group],
                            group[0][2], group[0][3], a.max_gap)
            if record:
                records.append(record)
    result = evaluate(records)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

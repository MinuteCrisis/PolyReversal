"""Evaluate a decayed realized-return gate without changing the running bot."""
import argparse
import json
import sqlite3
from dataclasses import replace
from pathlib import Path

from .models import Snapshot
from .pnl_optimizer import compact
from .simulator import Config, Simulator


def evaluate(rows, outcomes, times):
    periods = sorted({s.start for s in rows if s.market in outcomes})
    if len(periods) < 20:
        return {"status": "insufficient_intervals"}
    a, b = periods[int(.6*len(periods))], periods[int(.8*len(periods))]
    def block(lo, hi, purge):
        return [s for s in rows if s.market in outcomes and lo <= s.start < hi
                and (not purge or times.get(s.market, s.end+86400) <= hi)]
    train, valid, test = block(float("-inf"), a, True), block(a, b, True), block(b, float("inf"), False)
    if not all((train, valid, test)):
        return {"status": "insufficient_settled_blocks"}
    def run(data, config):
        result = Simulator(config).run(data, outcomes, resolution_times=times)
        days = max(1, (max(s.end for s in data)-min(s.start for s in data))/86400)
        return compact(result, days)
    def utility(r):
        return r["net_profit"]-r["max_drawdown_settled"]
    base = Config()
    train_base, valid_base = run(train, base), run(valid, base)
    configs = [replace(base, entry_filter="ev", ev_half_life=h, ev_z=z)
               for h in (21600, 86400) for z in (.5, 1.5)]
    ranked = sorted(((utility(r := run(train, c)), c, r) for c in configs),
                    key=lambda x: x[0], reverse=True)
    options = [(utility(r := run(valid, c)), c, training, r) for _,c,training in ranked[:2]]
    eligible = [x for x in options if x[3]["trades"] >= 10 and x[3]["net_profit"] > 0
                and x[0] > utility(valid_base)]
    chosen = max(eligible, key=lambda x: x[0]) if eligible else None
    result = {"status": "evaluated", "selected": bool(chosen), "training_baseline": train_base,
              "validation_baseline": valid_base, "test_baseline": run(test, base),
              "warning": "Cold-start blocks and simulated fills. Gate learns only from settled trades."}
    if chosen:
        _, c, training, validation = chosen
        result.update(settings={"half_life": c.ev_half_life, "z": c.ev_z}, training=training,
                      validation=validation, test=run(test, c))
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots ORDER BY ts,market")]
    report = evaluate(rows, outcomes, times)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

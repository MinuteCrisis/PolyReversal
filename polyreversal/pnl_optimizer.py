"""Portfolio-level chronological search with a locked final test block."""
import argparse
import json
import sqlite3
from dataclasses import asdict, replace
from itertools import product
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor

from .models import Snapshot
from .simulator import Config, Simulator


def candidates(base):
    for entry, target, wait, exit_policy in product((.15, .20, .25, .30),
            (.70, .80, .90), (180, 300), ("hold", "sell")):
        yield replace(base, entry=entry, pair_target=target, max_wait=wait, exit_policy=exit_policy)


def compact(result, days):
    return {k: result[k] for k in ("net_profit", "trades", "hedge_completion_rate",
            "max_drawdown_settled", "profit_factor", "longest_losing_streak",
            "average_success", "average_failed", "profit_by_coin")} | {
                "net_per_calendar_day": result["net_profit"]/days if days else 0}


_worker_data = None


def _init_worker(rows, outcomes, times):
    global _worker_data
    _worker_data = rows, outcomes, times


def _worker_evaluate(config):
    rows, outcomes, times = _worker_data
    days = max(1, (max(s.end for s in rows)-min(s.start for s in rows))/86400)
    return compact(Simulator(config).run(rows, outcomes, resolution_times=times), days)


def search(rows, outcomes, times, base=Config(), min_trades=10, configurations=None, workers=1):
    starts = sorted({s.start for s in rows if s.market in outcomes})
    if len(starts) < 10:
        return {"status": "insufficient_intervals"}
    a, b = starts[int(.6*len(starts))], starts[int(.8*len(starts))]
    # A label must have been available before the next block begins.
    def block(lo, hi, purge):
        return [s for s in rows if s.market in outcomes and lo <= s.start < hi
                and (not purge or times.get(s.market, s.end+86400) <= hi)]
    train = block(float("-inf"), a, True)
    valid = block(a, b, True)
    test = block(b, float("inf"), False)
    if not all((train, valid, test)):
        return {"status": "insufficient_settled_blocks", "cutoffs": [a, b]}
    def evaluate(data, config):
        r = Simulator(config).run(data, outcomes, resolution_times=times)
        days = max(1, (max(s.end for s in data)-min(s.start for s in data))/86400)
        return compact(r, days)
    def utility(r):
        return r["net_profit"]-r["max_drawdown_settled"]
    configs = list(candidates(base) if configurations is None else configurations)
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                                 initargs=(train, outcomes, times)) as pool:
            training_results = list(pool.map(_worker_evaluate, configs, chunksize=1))
    else:
        training_results = [evaluate(train, c) for c in configs]
    ranked = []
    for c, r in zip(configs, training_results):
        if r["trades"] >= min_trades:
            ranked.append((utility(r), c, r))
    ranked.sort(key=lambda x: x[0], reverse=True)
    finalists = [(evaluate(valid, c), c, r) for _,c,r in ranked[:10]]
    baseline_valid = evaluate(valid, base)
    eligible = [x for x in finalists if x[0]["trades"] >= min_trades
                and x[0]["net_profit"] > 0 and utility(x[0]) > utility(baseline_valid)]
    chosen = max(eligible, key=lambda x: utility(x[0])) if eligible else None
    report = {"status": "evaluated", "starting_balance": base.balance,
              "cutoffs": [a, b], "training_candidates": len(ranked),
              "validation_baseline": baseline_valid, "selected": bool(chosen),
              "test_baseline": evaluate(test, base),
              "warning": "Simulated fills and immediate merges. The final test is evaluated once."}
    if chosen:
        validation, config, training = chosen
        report.update(config=asdict(config), training=training, validation=validation,
                      test=evaluate(test, config))
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/polyreversal.sqlite")
    p.add_argument("--config")
    p.add_argument("--output", default="reports/pnl-optimization.json")
    p.add_argument("--min-trades", type=int, default=10)
    args = p.parse_args()
    base = Config(**json.loads(Path(args.config).read_text(encoding="utf-8"))) if args.config else Config()
    with sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots ORDER BY ts,market")]
    report = search(rows, outcomes, times, base, args.min_trades)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

"""Chronological policy selection with independently settled fold portfolios."""
from dataclasses import replace
import argparse
import json
import sqlite3
from pathlib import Path

from .models import Snapshot
from .simulator import Config, Simulator


def policies():
    c = Config()
    return {"baseline": c, "higher_entry": replace(c, entry=.30, pair_target=.90),
            "sell": replace(c, exit_policy="sell"),
            "score60": replace(c, min_score=.60)}


def evaluate(rows, outcomes, times, fold_intervals=12, lookback=48, min_trades=5):
    if fold_intervals < 1 or lookback < 1 or min_trades < 1:
        raise ValueError("Invalid fold settings")
    configs = policies()
    starts = sorted({s.start for s in rows})
    if len(starts) <= lookback+fold_intervals:
        return {"status": "insufficient_intervals", "intervals": len(starts)}
    by_start = {}
    for s in rows:
        by_start.setdefault(s.start, []).append(s)

    def replay(stamps, config):
        # Only fully resolved markets can be used. At selection time the
        # caller additionally filters labels to the information cutoff.
        books = sorted((s for t in stamps for s in by_start[t]
                        if s.market in outcomes), key=lambda s: (s.ts, s.market))
        if not books:
            return {"net_profit": 0, "trades": 0}
        return Simulator(config).run(books, outcomes, resolution_times=times)

    balances = dict.fromkeys([*configs, "selected"], 25.0)
    folds = []
    for i in range(lookback, len(starts)-fold_intervals+1, fold_intervals):
        cutoff = starts[i]
        # Purge any market whose final label was unavailable at cutoff.
        past = starts[max(0, i-lookback):i]
        past_rows = [s for t in past for s in by_start[t]
                     if s.market in outcomes and times.get(s.market, float("inf")) <= cutoff]
        scores = {}
        for name, config in configs.items():
            if past_rows:
                r = Simulator(config).run(sorted(past_rows, key=lambda s: (s.ts, s.market)),
                                          outcomes, resolution_times=times)
                if r["trades"] >= min_trades:
                    scores[name] = r["net_profit"] - r["max_drawdown_settled"]
        chosen = max(scores, key=scores.get) if scores else "baseline"
        future = starts[i:i+fold_intervals]
        results = {}
        for name in balances:
            policy = chosen if name == "selected" else name
            balance = balances[name]
            if balance <= 0:
                results[name] = {"ending": balance, "trades": 0}
                continue
            # Do not trade markets that settle after the next fold starts.
            # This prevents reinvesting unavailable proceeds across folds.
            boundary = starts[i+fold_intervals] if i+fold_intervals < len(starts) else float("inf")
            eligible = [t for t in future if all(
                s.market in outcomes and times.get(s.market, float("inf")) <= boundary
                for s in by_start[t])]
            r = replay(eligible, replace(configs[policy], balance=balance))
            balances[name] += r["net_profit"]
            results[name] = {"ending": balances[name], "trades": r["trades"]}
        folds.append({"cutoff": cutoff, "selected": chosen, "training_scores": scores,
                      "results": results})
    return {"status": "evaluated", "balances": balances, "folds": folds,
            "warning": "Fold boundaries exclude unsettled intervals. Final fold uses resolved labels; "
                       "simulated fills and cold-start training limit inference."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--lookback", type=int, default=48)
    p.add_argument("--fold", type=int, default=12)
    a = p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL"))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at IS NOT NULL"))
        rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
            "SELECT payload FROM snapshots ORDER BY ts,market")]
    result = evaluate(rows, outcomes, times, a.fold, a.lookback)
    Path(a.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["balances"] if "balances" in result else result))


if __name__ == "__main__":
    main()

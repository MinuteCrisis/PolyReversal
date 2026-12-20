"""Compare a single delayed entry retry with the frozen paper baseline."""
import argparse
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .buffered_entry_research import BufferedEntrySimulator
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .retry_entry_research import RetryEntrySimulator
from .reversal_graph_audit import inspect as inspect_graph
from .simulator import Config


def run(path, hours=2, as_of=None, experiment="retry"):
    if hours <= 0:
        raise ValueError("Positive window required")
    now = time.time()-10 if as_of is None else as_of
    uri = Path(path).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        settings = json.loads(db.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
        cursor = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            JOIN markets m ON m.id=s.market WHERE s.ts>=? AND s.ts<=? AND m.resolved_at<=?
            ORDER BY s.market,s.ts""", (now-hours*3600, now, now))
        markets = []
        for market, group in groupby(cursor, key=lambda r: r[0]):
            group = list(group)
            rows = [Snapshot.parse(json.loads(r[1])) for r in group]
            if group[0][2] not in ("UP", "DOWN") or max([rows[0].ts-rows[0].start,
                rows[-1].end-rows[-1].ts]+[b.ts-a.ts for a,b in zip(rows, rows[1:])]) > config.max_age:
                continue
            markets.append((market, rows, group[0][2], group[0][3]))
    starts = sorted({r[1][0].start for r in markets})
    if len(starts) < 3:
        return {"status": "insufficient_intervals", "complete_markets": len(markets)}
    folds = []
    for i in range(3):
        subset = [r for r in markets if r[1][0].start in starts[i*len(starts)//3:(i+1)*len(starts)//3]]
        snapshots = sorted((s for _, rows, _, _ in subset for s in rows), key=lambda s: (s.ts, s.market))
        outcomes = {m: o for m, _, o, _ in subset}
        times = {m: t for m, _, _, t in subset}
        end = max(max(s.end+config.settlement_delay for s in snapshots), max(times.values()))+1
        graphs = {}
        for market, history, outcome, resolved in subset:
            graph = inspect_graph(history, config, outcome, resolved, now)
            if graph["desirable"]:
                graphs[market] = {"coin": history[0].coin,
                    "reference_reversal": graph["reference_reversal"],
                    "latency_depth_candidate": graph["latency_depth_candidate"],
                    "isolated_reasons": graph["isolated_baseline"]["diagnostic_reasons"],
                    "portfolio": {}}
        scenarios = {}
        for stress, cfg in (("base", config), ("conservative", replace(config, latency=3,
                              execution_depth=.5, execution_slippage=.01))):
            variants = (("baseline", PrearmedHedgeSimulator(cfg)),)
            if experiment == "retry":
                variants += (("retry_2s", RetryEntrySimulator(cfg, retry_delay=2)),
                             ("retry_10s", RetryEntrySimulator(cfg, retry_delay=10)))
            elif experiment == "buffer":
                variants += (("buffer_01", BufferedEntrySimulator(cfg, entry_buffer=.01)),
                             ("buffer_02", BufferedEntrySimulator(cfg, entry_buffer=.02)))
            else:
                raise ValueError("Unknown experiment")
            for name, sim in variants:
                result = sim.run(snapshots, outcomes, as_of=end, resolution_times=times, audit=True)
                events = Counter(e["event"] for e in result["execution_audit"])
                traded = {t["market"] for t in result["trade_details"]}
                per_market = {}
                for event in result["execution_audit"]:
                    if event["market"] in graphs:
                        per_market.setdefault(event["market"], Counter())[event["event"]] += 1
                for market, graph in graphs.items():
                    graph["portfolio"][stress+"/"+name] = {"closed_trade": market in traded,
                        "events": dict(per_market.get(market, {}))}
                scenarios[stress+"/"+name] = {"pnl": result["net_profit"], "trades": result["trades"],
                    "drawdown": result["max_drawdown_settled"], "retries": events["entry_retry_scheduled"],
                    "unfilled": events["entry_unfilled"]}
        folds.append({"start": snapshots[0].ts, "markets": len(subset), "scenarios": scenarios,
                      "desirable_graphs": graphs})
    totals = {key: {field: sum(f["scenarios"][key][field] for f in folds)
                    for field in ("pnl", "trades", "retries", "unfilled")}
              for key in folds[0]["scenarios"]}
    return {"status": "evaluated", "experiment": experiment, "as_of": now, "complete_markets": len(markets), "folds": folds,
            "totals": totals, "warning": "Exploratory complete-path replay. Each block starts at $25. "
            "Totals sum independent blocks. Retry can increase exposure and losses. Assumed fills only."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--hours", type=float, default=2)
    p.add_argument("--as-of", type=float)
    p.add_argument("--experiment", choices=("retry", "buffer"), default="retry")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.hours, a.as_of, a.experiment)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result.get("totals", result), indent=2))

if __name__ == "__main__":
    main()

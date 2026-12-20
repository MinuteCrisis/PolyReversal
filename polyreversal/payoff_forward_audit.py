"""Read-only stage audit of the frozen payoff paper shadow."""
import argparse
import json
import logging
import sqlite3
import time
from collections import Counter
from contextlib import closing
from itertools import groupby
from pathlib import Path

from .models import Snapshot
from .loss_postmortem import HistoryCache, classify
from .hedge_diagnostic import diagnose
from .opportunity_audit import first_signal
from .payoff_gate_study import predict, selected
from .payoff_shadow import connect_source, signature
from .predictor import features
from .prearmed_hedge_simulator import scheduled_target
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .reconcile import reconcile
from .reversal_graph_audit import inspect as inspect_graph
from .delayed_merge_research import DelayedMergeSimulator
from .simulator import Config
from .supervisor import exclusive


class WatermarkedHistory(HistoryCache):
    def __init__(self, watermark):
        super().__init__()
        self.watermark = watermark

    def history(self, db, market):
        return [s for s in super().history(db, market) if s.ts <= self.watermark]


def inspect_loss(db, trade, config, cache, watermark):
    history = cache.history(db, trade["market"])
    outcome = db.execute("SELECT outcome FROM markets WHERE id=? AND resolved_at<=?",
                         (trade["market"], watermark)).fetchone()
    evidence = diagnose(trade, history, config,
        lambda elapsed: scheduled_target(config.pair_target, max(0, elapsed-config.latency)))
    cause, next_test = classify(trade, evidence, outcome[0] if outcome else None)
    return {"market": trade["market"], "coin": trade["coin"], "pnl": trade["pnl"],
            "exit_reason": trade["reason"], "cause_hypothesis": cause, "next_test": next_test,
            "hedge_evidence": evidence, "timeline": trade["timeline"]}


def run(source, state, artifact_path):
    artifact = json.loads(Path(artifact_path).read_text(encoding="utf-8"))
    uri = Path(state).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as shadow:
        saved = shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
    if not saved:
        return {"status": "not_started"}
    data = json.loads(saved[0])
    if data["signature"] != signature(artifact):
        return {"status": "signature_mismatch"}
    config = Config(**artifact["config"])
    accounts, trades, positions = {}, {}, {}
    for name, cp in data["checkpoints"].items():
        model = {**data["models"][name], "cash": cp["cash"], "trade_details": cp["trades"],
                 "open_positions": list(cp["positions"].values())}
        accounts[name] = reconcile(model)
        trades[name] = {t["market"]: t for t in cp["trades"]}
        positions[name] = cp["positions"]
    counts, signals, losses, graphs = Counter(), [], {}, []
    with closing(connect_source(source)) as db:
        db.execute("BEGIN")
        cache = WatermarkedHistory(data["watermark"])
        for name, ledger in trades.items():
            losses[name] = [inspect_loss(db, t, config, cache, data["watermark"])
                            for t in ledger.values() if t["pnl"] < 0]
        cursor = db.execute("""SELECT s.market,s.payload,m.outcome,m.resolved_at FROM snapshots s
            LEFT JOIN markets m ON m.id=s.market WHERE s.ts>? AND s.ts<=?
            AND json_extract(s.payload,'$.start')>=? ORDER BY s.market,s.ts""",
            (data["start"], data["watermark"], data["start"]))
        for market, group in groupby(cursor, key=lambda r: r[0]):
            group = list(group)
            history = [Snapshot.parse(json.loads(r[1])) for r in group]
            counts["markets"] += 1
            counts["snapshots"] += len(history)
            graph = inspect_graph(history, config, group[0][2], group[0][3], data["watermark"])
            counts["graph_"+graph["status"]] += 1
            if graph["desirable"]:
                outcome, resolved = group[0][2], group[0][3]
                known = outcome in ("UP", "DOWN") and resolved is not None and resolved <= data["watermark"]
                policy = {"model": artifact["model"], "threshold": artifact["threshold"]}
                gated = DelayedMergeSimulator(config, payoff_policy=policy).run(history,
                    {market: outcome} if known else {}, as_of=data["watermark"],
                    resolution_times={market: resolved} if known else {}, audit=True)
                gate_events = dict(Counter(e["event"] for e in gated["execution_audit"]))
                portfolio = {name: ("closed" if market in trades[name] else
                    "open" if market in positions[name] else "no_position") for name in trades}
                graphs.append({"market": market, "coin": history[0].coin, **graph,
                               "isolated_gate_events": gate_events, "portfolio": portfolio})
            i = first_signal(history, config)
            if i is None:
                continue
            s = history[i]
            side = min((s.book(k).asks[0].price, k) for k in ("UP", "DOWN")
                       if s.book(k).asks and s.book(k).asks[0].price <= config.entry)[1]
            estimate = predict(artifact["model"], {"coin": s.coin, "features": features(history[:i+1], side, config)})
            take = selected(None, estimate, artifact["threshold"])
            counts["first_signals"] += 1
            counts["estimated_accept" if take else "estimated_reject"] += 1
            observed = {}
            for name, ledger in trades.items():
                if market in ledger:
                    t = ledger[market]
                    observed[name] = {"pnl": t["pnl"], "reason": t["reason"],
                                      "first_leg_cost": t["first_leg_cost"], "hedge_cost": t["hedge_cost"]}
            outcome, resolved = group[0][2], group[0][3]
            known = outcome in ("UP", "DOWN") and resolved is not None and resolved <= data["watermark"]
            isolated = PrearmedHedgeSimulator(config).run(history, {market: outcome} if known else {},
                as_of=data["watermark"], resolution_times={market: resolved} if known else {}, audit=True)
            events = Counter(e["event"] for e in isolated["execution_audit"])
            for event in ("entry_requested", "entry_unfilled", "entry_expired"):
                if events[event]:
                    counts["isolated_"+event] += 1
            signals.append({"market": market, "coin": s.coin, "ts": s.ts, "side": side,
                            "estimated_payoff": estimate, "first_signal_accepted": take,
                            "isolated_execution_events": dict(events),
                            "isolated_open_positions": len(isolated["open_positions"]),
                            "closed_portfolio_trades": observed})
    return {"status": "evaluated", "start": data["start"], "watermark": data["watermark"],
            "counts": dict(counts), "accounting": accounts, "loss_postmortems": losses,
            "desirable_graphs": graphs, "signals": signals,
            "warning": "First-signal estimates are diagnostic. Portfolio risk limits can defer or block entries. "
                       "Open positions and incomplete paths have no closed-trade P&L here."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/payoff-shadow-v1.sqlite")
    p.add_argument("--artifact", default="data/payoff-policy-v1.json")
    p.add_argument("--output", default="reports/payoff-forward-audit.json")
    p.add_argument("--interval", type=float)
    a = p.parse_args()
    def publish():
        result = run(a.db, a.state, a.artifact)
        path = Path(a.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix+".tmp")
        temp.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        temp.replace(path)
        return result
    if a.interval is None:
        result = publish()
        print(json.dumps({k: v for k, v in result.items() if k not in ("signals", "loss_postmortems", "desirable_graphs")}, indent=2))
        return
    if a.interval < 1:
        p.error("Interval must be positive")
    with exclusive(Path(a.output).with_suffix(".lock")):
        while True:
            try:
                publish()
            except Exception:
                logging.exception("Payoff forward audit failed")
            time.sleep(a.interval)

if __name__ == "__main__":
    main()

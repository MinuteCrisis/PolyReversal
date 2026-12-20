"""Read-only stage audit of the frozen payoff paper shadow."""
import argparse
import json
import logging
import sqlite3
import time
from collections import Counter
from datetime import datetime, timezone
from statistics import mean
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
from .risk_metrics import liquidation_drawdown
from .delayed_merge_research import DelayedMergeSimulator
from .simulator import Config
from .supervisor import exclusive


def closed_statistics(trades, eligible_signals):
    """Closed results in completion order; unresolved signals remain in the denominator."""
    ordered = sorted(trades, key=lambda t: next(
        (x["ts"] for x in reversed(t.get("timeline", [])) if x["state"] == "COMPLETED"), 0))
    daily, streak, longest = {}, 0, 0
    for trade in ordered:
        ts = next((x["ts"] for x in reversed(trade.get("timeline", []))
                   if x["state"] == "COMPLETED"), None)
        if ts is not None:
            day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
            daily[day] = daily.get(day, 0) + trade["pnl"]
        streak = streak+1 if trade["pnl"] < 0 else 0
        longest = max(longest, streak)
    pnl = [t["pnl"] for t in ordered]
    return {"realized_per_eligible_signal": sum(pnl)/eligible_signals if eligible_signals else None,
            "largest_loss": min(pnl) if pnl and min(pnl) < 0 else None,
            "longest_losing_streak": longest, "realized_by_utc_completion_day": daily,
            "confidence_interval_status": "requires_independent_time_blocks"}


def research_summary(markets, graphs, signals, ledgers):
    """Descriptive market-level statistics, with hindsight and realized results separate."""
    grouped = {}
    for coin in sorted({m["coin"] for m in markets}):
        ms = [m for m in markets if m["coin"] == coin]
        gs = [g for g in graphs if g["coin"] == coin]
        ss = [s for s in signals if s["coin"] == coin]
        candidates = [g["best_execution_candidate"] for g in gs if g.get("best_execution_candidate")
                      and g["latency_depth_candidate"]]
        policy = {}
        hours = {m["market"]: m["hour"] for m in ms}
        for name, ledger in ledgers.items():
            ts = [t for t in ledger.values() if t["coin"] == coin]
            pairs = [t["pnl"] for t in ts if t["completed_pair"]]
            losses = [t["pnl"] for t in ts if t["pnl"] < 0]
            hourly = {}
            for t in ts:
                hour = hours.get(t["market"], "unknown")
                bucket = hourly.setdefault(hour, {"closed": 0, "net_pnl": 0})
                bucket["closed"] += 1
                bucket["net_pnl"] += t["pnl"]
            policy[name] = {"closed": len(ts), "pairs": len(pairs),
                "pairs_per_closed": len(pairs)/len(ts) if ts else None,
                "nonpairs_per_closed": 1-len(pairs)/len(ts) if ts else None,
                "mean_pair_pnl": mean(pairs) if pairs else None,
                "mean_loss": mean(losses) if losses else None,
                "realized_per_signal": sum(t["pnl"] for t in ts)/len(ss) if ss else None,
                "by_utc_market_start_hour": hourly}
        costs = [c["pair_cost_per_share"] for c in candidates]
        durations = [c["second_fill_ts"]-c["first_fill_ts"] for c in candidates]
        grouped[coin] = {"markets": len(ms),
            "reference_observed": sum(m["reference_observed"] for m in ms),
            "reference_reversals": sum(m["reference_reversal"] for m in ms),
            "complete_coverage": sum(m["coverage_complete"] for m in ms),
            "quoted_candidates": sum(g["profitable_quoted_swing"] for g in gs),
            "depth_candidates": sum(g["opportunity_funnel"]["C_depth_supported_pair"] for g in gs),
            "latency_candidates": len(candidates), "first_signals": len(ss),
            "hindsight_cost_range": [min(costs), max(costs)] if costs else None,
            "hindsight_mean_pair_seconds": mean(durations) if durations else None,
            "by_utc_start_hour": dict(Counter(m["hour"] for m in ms)),
            "policies": policy}
    return grouped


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
    counts, signals, losses, graphs, markets = Counter(), [], {}, [], []
    by_coin, risk_books = {}, []
    held_markets = set().union(*(set(t) | set(positions[n]) for n, t in trades.items()))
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
            if market in held_markets:
                risk_books.extend(history)
            coin_counts = by_coin.setdefault(history[0].coin, Counter())
            coin_counts["markets"] += 1
            counts["markets"] += 1
            counts["snapshots"] += len(history)
            graph = inspect_graph(history, config, group[0][2], group[0][3], data["watermark"])
            markets.append({"market": market, "coin": history[0].coin,
                "hour": datetime.fromtimestamp(history[0].start, timezone.utc).strftime("%H"),
                "reference_observed": bool(graph.get("reference_samples")),
                "reference_reversal": bool(graph.get("reference_reversal")),
                "coverage_complete": bool(graph.get("coverage_complete"))})
            counts["graph_"+graph["status"]] += 1
            coin_counts["graph_"+graph["status"]] += 1
            if graph["desirable"]:
                coin_counts["latency_depth_candidates"] += int(graph["latency_depth_candidate"])
                for event, count in graph["isolated_baseline"]["events"].items():
                    coin_counts["isolated_"+event] += count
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
            coin_counts["first_signals"] += 1
            counts["estimated_accept" if take else "estimated_reject"] += 1
            coin_counts["estimated_accept" if take else "estimated_reject"] += 1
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
    performance = {}
    for name, cp in data["checkpoints"].items():
        closed, opened = cp["trades"], list(cp["positions"].values())
        pnls = [t["pnl"] for t in closed]
        wins, losses_pnl = [p for p in pnls if p > 0], [p for p in pnls if p < 0]
        fees = sum(f["fee"] for t in closed for f in t.get("fills", []))
        mark = liquidation_drawdown(config.balance, closed, opened, risk_books, data["watermark"],
                                    config.max_age)
        realized = sum(pnls)
        ending_mark = mark["ending_liquidation_equity"]
        asset_results = {}
        for t in closed:
            asset = asset_results.setdefault(t["coin"], {"closed": 0, "net_pnl": 0, "pairs": 0})
            asset["closed"] += 1
            asset["net_pnl"] += t["pnl"]
            asset["pairs"] += int(t["completed_pair"])
        reserved = sum(p.get("reserved", 0) for p in opened)
        performance[name] = {
            "starting": config.balance, "cost_basis_equity": data["models"][name]["ending"],
            "cash": cp["cash"], "reserved": reserved, "cash_less_reservations": cp["cash"]-reserved,
            "realized_net_pnl": realized, "closed_trade_fees": fees,
            "gross_closed_pnl": realized+fees, "closed": len(closed), "open": len(opened),
            "pairs": sum(bool(t["completed_pair"]) for t in closed),
            "wins": len(wins), "losses": len(losses_pnl),
            "average_win": sum(wins)/len(wins) if wins else None,
            "average_loss": sum(losses_pnl)/len(losses_pnl) if losses_pnl else None,
            "profit_factor": sum(wins)/-sum(losses_pnl) if losses_pnl else None,
            "mean_closed_pnl": realized/len(closed) if closed else None,
            **closed_statistics(closed, counts["first_signals"]),
            "unrealized_liquidation_pnl": ending_mark-config.balance-realized if ending_mark is not None else None,
            "liquidation": mark, "by_coin": asset_results}
    return {"status": "evaluated", "start": data["start"], "watermark": data["watermark"],
            "counts": dict(counts), "accounting": accounts, "loss_postmortems": losses,
            "by_coin": {k: dict(v) for k, v in by_coin.items()}, "performance": performance,
            "research_by_coin": research_summary(markets, graphs, signals, trades),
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

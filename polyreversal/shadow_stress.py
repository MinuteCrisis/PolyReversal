"""Replay a frozen paper shadow window under fixed execution stresses."""
import argparse
import json
import sqlite3
from contextlib import closing, ExitStack
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from .adaptive_hedge_simulator import AdaptiveHedgeSimulator
from .daily_budget_shadow import identity
from .fixed_portfolio_eval import STRESSES
from .fee_precision_audit import rounded_fee
from .models import Snapshot
from .pnl_breakdown import breakdown
from .prearmed_hedge_simulator import PrearmedHedgeSimulator
from .prearmed_budget_simulator import PrearmedBudgetSimulator
from .prearmed_sell_stop import PrearmedSellStop
from .simulator import Config, Simulator

CANDIDATES = {
    "prearmed": (PrearmedHedgeSimulator, "prearmed_hedge_simulator.py", "prearmed-hedge-shadow"),
    "prearmed_budget": (PrearmedBudgetSimulator, "prearmed_budget_simulator.py", "prearmed-budget-shadow"),
    "prearmed_sell_stop": (PrearmedSellStop, "prearmed_sell_stop.py", "prearmed-sell-stop-shadow"),
}


def trade_attribution(base, stressed):
    """Attribute realized P&L changes by market, including unmatched closes."""
    def group(trades):
        markets = {}
        for t in trades:
            row = markets.setdefault(t["market"], {"pnl": 0.0, "trades": 0, "reasons": [], "executions": []})
            row["pnl"] += t["pnl"]
            row["trades"] += 1
            row["reasons"].append(t.get("reason"))
            fills = t.get("fills", [])
            row["executions"].append({"coin": t.get("coin"), "side": t.get("side"),
                "pnl": t["pnl"], "completed_pair": t.get("completed_pair"),
                "first_leg_cost": t.get("first_leg_cost"), "hedge_cost": t.get("hedge_cost"),
                "fills": [{k: f.get(k) for k in ("ts", "action", "leg", "side", "quantity", "notional", "fee")}
                          for f in fills]})
        return markets

    a, b = group(base), group(stressed)
    rows = []
    for market in sorted(a.keys() | b.keys()):
        left, right = a.get(market), b.get(market)
        rows.append({"market": market, "base": left, "stress": right,
                     "realized_delta": (right["pnl"] if right else 0) - (left["pnl"] if left else 0),
                     "status": "both_closed" if left and right else
                               "base_only_closed" if left else "stress_only_closed"})
    rows.sort(key=lambda r: (r["realized_delta"], r["market"]))
    return {"realized_delta": sum(r["realized_delta"] for r in rows), "markets": rows,
            "warning": "Closed-trade attribution only. Unmatched closes may be open in the other "
                       "scenario. Sizing and portfolio constraints can change later trades."}


def execute(factory, config, scenario, *args, **kwargs):
    """Apply per-level fee rounding only in the isolated stress scenario."""
    with ExitStack() as stack:
        if scenario == "fee_queue_proxy":
            def rounded(levels, rate):
                return float(rounded_fee(levels, rate)[0])
            for module in ("simulator", "adaptive_hedge_simulator", "risk_budget_simulator",
                           "prearmed_hedge_simulator", "prearmed_budget_simulator"):
                stack.enter_context(patch("polyreversal."+module+".fill_fee", rounded))
        return factory(config).run(*args, **kwargs)


def run(source, state, chunk_seconds=3600, candidate="prearmed", fee_queue_proxy=False):
    if chunk_seconds <= 0:
        raise ValueError("Chunk duration must be positive")
    if candidate not in CANDIDATES:
        raise ValueError("Unknown candidate")
    factory, candidate_file, _ = CANDIDATES[candidate]
    with closing(sqlite3.connect(Path(state).resolve().as_uri()+"?mode=ro", uri=True)) as shadow:
        row = shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if row is None:
            return {"status": "not_started"}
        saved = json.loads(row[0])
    start, end = saved["start"], saved["watermark"]
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        settings = json.loads(db.execute(
            "SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
        if saved["signature"] != identity(config, candidate_file):
            return {"status": "configuration_changed"}
        outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE resolved_at<=?", (end,)))
        times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (end,)))
        factories = [("control", Simulator), (candidate, factory)]
        if candidate == "prearmed":
            factories.append(("delayed", AdaptiveHedgeSimulator))
        stresses = dict(STRESSES)
        if fee_queue_proxy:
            stresses["fee_queue_proxy"] = {"latency": 5, "execution_depth": .4, "execution_slippage": .01}
        cases = {(name, factory_stress): (simulator, replace(config, **options))
                 for name, simulator in factories
                 for factory_stress, options in stresses.items()}
        checkpoints = {}
        cursor = start
        while cursor < end:
            boundary = min(end, cursor+chunk_seconds)
            rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE ts>? AND ts<=? ORDER BY ts,market",
                (cursor, boundary))]
            for key, (factory, cfg) in cases.items():
                result = execute(factory, cfg, key[1], rows, outcomes, as_of=boundary,
                                 resolution_times=times, checkpoint=checkpoints.get(key), save_checkpoint=True)
                checkpoints[key] = result.pop("checkpoint")
            cursor = boundary
        results, candidate_trades = {}, {}
        for key, (factory, cfg) in cases.items():
            result = execute(factory, cfg, key[1], [], outcomes, as_of=end, resolution_times=times,
                             checkpoint=checkpoints.get(key))
            if key[0] == candidate:
                candidate_trades[key[1]] = result["trade_details"]
            results["/".join(key)] = {
                "ending_at_cost": result["ending"], "net_pnl": result["net_profit"],
                "open_positions": len(result["open_positions"]),
                "max_drawdown_settled": result["max_drawdown_settled"],
                **breakdown(result)}
    saved_pnl = saved["models"].get(candidate, {}).get("net_profit")
    replay_pnl = results[candidate+"/base"]["net_pnl"]
    return {"status": "evaluated", "start": start, "end": end, "policies": results,
            "candidate_attribution": {stress: trade_attribution(candidate_trades["base"], trades)
                                      for stress, trades in candidate_trades.items() if stress != "base"},
            "candidate": candidate, "saved_candidate_base_pnl": saved_pnl,
            **({"saved_prearmed_base_pnl": saved_pnl} if candidate == "prearmed" else {}),
            "base_replay_matches_saved": saved_pnl is not None and abs(saved_pnl-replay_pnl) < 1e-6,
            "warning": "Exploratory replay of the same window. Stress assumes reduced displayed "
                       "depth and adverse price changes. Prearmed queue position is unverified. "
                       "The optional fee_queue_proxy uses per-level half-up fee rounding and "
                       "40% depth for both legs. It does not simulate maker queue priority."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--candidate", choices=CANDIDATES, default="prearmed")
    p.add_argument("--state")
    p.add_argument("--output")
    p.add_argument("--fee-queue-proxy", action="store_true")
    a = p.parse_args()
    stem = CANDIDATES[a.candidate][2]
    result = run(a.db, a.state or f"data/{stem}.sqlite", candidate=a.candidate,
                 fee_queue_proxy=a.fee_queue_proxy)
    default_output = (f"reports/{stem}-fee-queue-proxy.json" if a.fee_queue_proxy else
                      "reports/prearmed-forward-stress.json" if a.candidate == "prearmed" else
                      f"reports/{stem}-stress.json")
    path = Path(a.output or default_output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k: v["net_pnl"] for k,v in result.get("policies", {}).items()}))


if __name__ == "__main__":
    main()

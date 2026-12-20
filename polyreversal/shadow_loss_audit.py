"""Inspect all closed losses in the persistent daily-budget paper shadow."""
import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import replace
from pathlib import Path

from .daily_budget_shadow import identity
from .loss_postmortem import HistoryCache, inspect_trade
from .simulator import Config
from .partial_hedge_audit import inspect as inspect_partial
from .models import Snapshot


def run(source, state, candidate_file="risk_budget_simulator.py", history_cache=None):
    cache = history_cache if history_cache is not None else HistoryCache()
    with closing(sqlite3.connect(Path(source).resolve().as_uri()+"?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(Path(state).resolve().as_uri()+"?mode=ro", uri=True)) as shadow:
        src.execute("BEGIN")
        shadow.execute("BEGIN")
        row = shadow.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if not row:
            return {"status": "not_started", "models": {}}
        data = json.loads(row[0])
        settings = json.loads(src.execute("SELECT value FROM settings WHERE key='bot_settings'").fetchone()[0])
        config = Config(**settings["variants"]["drawdown_control"])
        if identity(config, candidate_file) != data["signature"]:
            return {"status": "configuration_changed", "models": {}}
        models = {}
        for name, checkpoint in data["checkpoints"].items():
            trade_config = (replace(config, exit_policy="sell", stop_bid=.10, max_wait=180)
                            if candidate_file == "prearmed_sell_stop.py" and name == "prearmed_sell_stop"
                            else config)
            target_at = None
            if candidate_file == "adaptive_hedge_simulator.py" and name == "adaptive":
                from .adaptive_hedge_simulator import scheduled_target
                target_at = lambda elapsed: scheduled_target(config.pair_target, elapsed)
            elif ((candidate_file == "prearmed_hedge_simulator.py" and name == "prearmed")
                  or (candidate_file == "prearmed_budget_simulator.py" and name == "prearmed_budget")
                  or (candidate_file == "prearmed_sell_stop.py" and name == "prearmed_sell_stop")):
                from .prearmed_hedge_simulator import scheduled_target
                target_at = lambda elapsed: scheduled_target(trade_config.pair_target, max(0, elapsed-trade_config.latency))
            records = [inspect_trade(src, trade, trade_config, target_at, cache) for trade in checkpoint["trades"]
                       if trade["pnl"] < 0]
            losing = [trade for trade in checkpoint["trades"] if trade["pnl"] < 0]
            for record, trade in zip(records, losing):
                history = cache.history(src, trade["market"])
                record["partial_hedge_evidence"] = inspect_partial(trade, history, trade_config, target_at)
            models[name] = {"losses": len(records), "loss_pnl": sum(r["pnl"] for r in records),
                            "hypotheses": dict(Counter(r["cause_hypothesis"] for r in records)),
                            "trades": records}
        return {"status": "evaluated", "watermark": data["watermark"], "models": models,
                "warning": "Causes are hypotheses based on recorded quotes. A missing hedge "
                           "crossing does not prove a loss was predictable."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--state", default="data/daily-budget-shadow.sqlite")
    p.add_argument("--candidate", choices=("budget", "adaptive", "prearmed", "prearmed_budget", "sell_stop"),
                   help="Required for a state file with a custom name")
    p.add_argument("--output", default="reports/shadow-loss-postmortems.json")
    a = p.parse_args()
    candidates = {"budget": "risk_budget_simulator.py",
                  "adaptive": "adaptive_hedge_simulator.py",
                  "prearmed": "prearmed_hedge_simulator.py",
                  "prearmed_budget": "prearmed_budget_simulator.py", "sell_stop": "prearmed_sell_stop.py"}
    known = {"daily-budget-shadow": "budget", "adaptive-hedge-shadow": "adaptive",
             "prearmed-hedge-shadow": "prearmed", "prearmed-budget-shadow": "prearmed_budget",
             "prearmed-sell-stop-shadow": "sell_stop"}
    candidate = a.candidate or known.get(Path(a.state).stem)
    if candidate is None:
        p.error("Specify --candidate for a custom state filename")
    result = run(a.db, a.state, candidates[candidate])
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"status": result["status"],
                      "losses": {k:v["losses"] for k,v in result["models"].items()}}))


if __name__ == "__main__":
    main()

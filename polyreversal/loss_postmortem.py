"""Read-only postmortems for every closed losing paper trade."""
import argparse
import json
import sqlite3
from collections import Counter, OrderedDict
from pathlib import Path

from .hedge_diagnostic import diagnose
from .models import Snapshot
from .simulator import Config


class HistoryCache:
    """Bound repeated book parsing within one read-only report."""
    def __init__(self, capacity=16):
        if capacity < 1:
            raise ValueError("Cache capacity must be positive")
        self.capacity = capacity
        self.items = OrderedDict()

    def history(self, db, market):
        if market not in self.items:
            self.items[market] = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (market,))]
            if len(self.items) > self.capacity:
                self.items.popitem(last=False)
        self.items.move_to_end(market)
        return self.items[market]


def classify(trade, evidence, outcome):
    status = evidence.get("status")
    if status == "missing_entry":
        return "missing_entry_evidence", "Repair trade timeline before attributing cause."
    if trade.get("completed_pair"):
        return "nonprofitable_pair", "Reconcile fill prices, quantities and fees."
    if status == "no_quote_crossing":
        return "hedge_target_not_observed", "Test an entry gate for failure to reach the hedge target."
    if status == "quote_without_full_fill":
        return "hedge_execution_risk", "Test depth and latency constraints before entry."
    if status == "full_fill_observed":
        return "possible_execution_or_policy_constraint", "Replay order timing, cash and exposure constraints."
    return "insufficient_evidence", "Collect missing books and execution details."


def exit_counterfactual(trade, outcome):
    """Compare recorded sales with holding the sold shares to settlement."""
    if outcome not in ("UP", "DOWN") or trade.get("side") not in ("UP", "DOWN"):
        return None
    sales = [f for f in trade.get("fills", []) if f.get("action") == "sell"
             and f.get("side") == trade["side"]]
    if not sales or any(not all(k in f for k in ("quantity", "notional", "fee")) for f in sales):
        return None
    quantity = sum(f["quantity"] for f in sales)
    proceeds = sum(f["notional"]-f["fee"] for f in sales)
    held_payout = quantity if outcome == trade["side"] else 0
    return {"sold_quantity": quantity, "net_sale_proceeds": proceeds,
            "settlement_value_if_held": held_payout,
            "sale_minus_hold": proceeds-held_payout,
            "scope": "Hindsight comparison for sold shares only. Excludes capital reuse."}


def inspect_trade(db, trade, config, target_at=None, history_cache=None):
    market = trade["market"]
    cache = history_cache if history_cache is not None else HistoryCache()
    history = cache.history(db, market)
    row = db.execute("SELECT outcome FROM markets WHERE id=?", (market,)).fetchone()
    outcome = row[0] if row else None
    evidence = diagnose(trade, history, config, target_at) if history else {"status": "missing_entry"}
    cause, action = classify(trade, evidence, outcome)
    exit_evidence = exit_counterfactual(trade, outcome)
    if exit_evidence is not None:
        effect = exit_evidence["sale_minus_hold"]
        cause = ("risk_exit_reduced_loss" if effect > 0 else
                 "risk_exit_sacrificed_settlement_value" if effect < 0 else "risk_exit_neutral")
        action = "Compare exit timing and execution against holding on fresh signals."
    return {"market": market, "coin": trade.get("coin"), "entry_side": trade.get("side"),
            "pnl": trade["pnl"], "settlement_outcome": outcome, "exit_reason": trade.get("reason"),
            "first_leg_cost": trade.get("first_leg_cost"), "hedge_cost": trade.get("hedge_cost"),
            "timeline": trade.get("timeline", []), "snapshots": len(history),
            "cause_hypothesis": cause, "next_test": action, "hedge_evidence": evidence,
            "exit_counterfactual": exit_evidence}


def run(path, history_cache=None):
    results = {}
    cache = history_cache if history_cache is not None else HistoryCache()
    with sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.execute("BEGIN")
        settings = {k: json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_report','bot_settings')")}
        for name, model in settings["bot_report"]["models"].items():
            config = Config(**settings["bot_settings"]["variants"][name])
            records = []
            for trade in model["trade_details"]:
                if trade["pnl"] >= 0:
                    continue
                records.append(inspect_trade(db, trade, config, history_cache=cache))
            results[name] = {"losses": len(records),
                "loss_pnl": sum(r["pnl"] for r in records),
                "hypotheses": dict(Counter(r["cause_hypothesis"] for r in records)),
                "trades": records}
    return {"models": results, "warning": "Hypotheses use observed books. Missing intervals can hide quotes. "
            "A missed hedge target does not prove the entry was predictably avoidable. "
            "Variants may share trades. Full-fill candidates ignore shared capital and order contention."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    report = run(a.db)
    Path(a.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: {x:v[x] for x in ("losses","loss_pnl","hypotheses")}
                      for k,v in report["models"].items()}, indent=2))


if __name__ == "__main__":
    main()

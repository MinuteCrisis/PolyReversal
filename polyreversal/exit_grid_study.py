"""Compare prearmed portfolio exits on chronological research blocks."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .fixed_portfolio_eval import evaluate
from .indexed_portfolio_eval import index_snapshots
from .prearmed_budget_simulator import PrearmedBudgetSimulator


def presets():
    options = {"hold": {"controller": "drawdown"}}
    for bid in (.05, .10, .15):
        for wait in (60, 180, 300):
            options[f"sell_{bid:.2f}_{wait}"] = {
                "controller": "drawdown", "exit_policy": "sell", "stop_bid": bid, "max_wait": wait}
    return options


def rank_blocks(result, stress="conservative"):
    """Rank by observed early and middle profit, leaving late results for comparison."""
    if result.get("status") != "evaluated":
        return {"status": result.get("status", "unavailable")}
    blocks = result["blocks"]
    names = [k.split("/")[0] for k in blocks["early"]["policies"] if k.endswith("/"+stress)]
    scores = {}
    for name in names:
        train = [blocks[b]["policies"][name+"/"+stress] for b in ("early", "middle")]
        scores[name] = {"profit": sum(r["net_profit"] for r in train),
                        "trades": sum(r["trades"] for r in train),
                        "drawdown": max(r["max_drawdown_settled"] for r in train)}
    eligible = [n for n in names if scores[n]["trades"] >= 5]
    chosen = max(eligible, key=lambda n: scores[n]["profit"]-scores[n]["drawdown"]) if eligible else "hold"
    return {"status": "evaluated", "selection_stress": stress, "scores": scores,
            "eligible_policies": eligible, "fallback_used": not bool(eligible),
            "selected": chosen, "late_selected": blocks["late"]["policies"][chosen+"/"+stress],
            "late_hold": blocks["late"]["policies"]["hold/"+stress]}


def run(path, names=None):
    definitions = presets()
    if names is not None:
        if "hold" not in names or any(n not in definitions for n in names):
            raise ValueError("Choose known policies including hold")
        definitions = {n: definitions[n] for n in names}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        index_snapshots(db)
        result = evaluate(db, time.time(), list(definitions), ["base", "conservative"],
                          simulator_factory=PrearmedBudgetSimulator, preset_options=definitions,
                          fee_scenario="current_category")
    return {"ranking": rank_blocks(result), "blocks": result,
            "warning": "Exploratory independent $25 blocks. Boundary settlements may cross selection cutoffs. "
                       "Late data has been inspected in prior studies. No forward validation is established."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--policies", nargs="+", choices=list(presets()))
    a = p.parse_args()
    result = run(a.db, a.policies)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(result["ranking"], indent=2))


if __name__ == "__main__":
    main()

"""Evaluate predeclared paper rules on chronological blocks without tuning."""
import argparse
import json
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

from .models import Snapshot
from .collector import COINS
from .simulator import Config, Simulator

PRESETS = {
    "baseline": {},
    "higher_entry": {"entry": .30, "pair_target": .90},
    "drawdown_control": {"controller": "drawdown"},
    "sell_exit": {"exit_policy": "sell"},
    "static_target97": {"pair_target": .97},
    "single_position": {"max_positions": 1},
    "smaller_exposure": {"max_positions": 1, "initial_fraction": .04,
                         "exposure_fraction": .10, "daily_loss_fraction": .04},
}
STRESSES = {
    "base": {},
    "conservative": {"latency": 3, "execution_depth": .5, "execution_slippage": .01},
    "severe": {"latency": 5, "execution_depth": .25, "execution_slippage": .02},
}

def fee_rates(scenario, coins):
    """Historical sensitivity assumptions, not reconstructed historical fees."""
    if scenario == "recorded":
        return None
    if scenario == "current_category":
        return {coin: .05 if coin == "BTC" else .01 for coin in coins}
    if scenario == "zero":
        return dict.fromkeys(coins, 0.0)
    raise ValueError("Unknown fee scenario")


def evaluate(db, now, presets=None, stresses=None, coins=COINS, fee_scenario="recorded",
             simulator_factory=Simulator, preset_options=None):
    coins = tuple(coins)
    if not coins:
        raise ValueError("At least one asset is required")
    rates = fee_rates(fee_scenario, coins)
    definitions = PRESETS if preset_options is None else preset_options
    placeholders = ",".join("?" for _ in coins)
    starts = [x[0] for x in db.execute("""SELECT DISTINCT json_extract(payload,'$.start')
        FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?
        AND json_extract(payload,'$.start') IS NOT NULL
        AND json_extract(payload,'$.coin') IN ("""+placeholders+") ORDER BY 1", (now, *coins))]
    if len(starts) < 10:
        return {"status": "insufficient_intervals"}
    a, b = starts[int(.6*len(starts))], starts[int(.8*len(starts))]
    end = starts[-1]+900
    outcomes = dict(db.execute("SELECT id,outcome FROM markets WHERE outcome IS NOT NULL AND resolved_at<=?", (now,)))
    times = dict(db.execute("SELECT id,resolved_at FROM markets WHERE resolved_at<=?", (now,)))
    result = {}
    for label, start, stop in (("early", starts[0], a), ("middle", a, b), ("late", b, end)):
        configs = {(p, s): replace(Config(), **definitions[p], **STRESSES[s])
                   for p in (presets or definitions) for s in (stresses or STRESSES)}
        checkpoints = {}
        cursor = start-0.000001
        while cursor < stop:
            boundary = min(stop, cursor+3600)
            rows = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                """SELECT s.payload FROM snapshots s JOIN markets m ON m.id=s.market
                WHERE s.ts>? AND s.ts<=? AND json_extract(m.payload,'$.coin') IN ("""
                + placeholders+") ORDER BY s.ts,s.market",
                (cursor, boundary if boundary < stop else stop-.000001, *coins))]
            if rates is not None:
                rows = [replace(s, fee_rate=rates[s.coin]) for s in rows]
            for key, config in configs.items():
                r = simulator_factory(config).run(rows, outcomes, as_of=boundary, resolution_times=times,
                                          checkpoint=checkpoints.get(key), save_checkpoint=True)
                checkpoints[key] = r.pop("checkpoint")
            cursor = boundary
        result[label] = {"start": start, "end": stop, "policies": {}}
        for key, config in configs.items():
            r = simulator_factory(config).run([], outcomes, as_of=now, resolution_times=times,
                                      checkpoint=checkpoints[key])
            result[label]["policies"]["/".join(key)] = {
                **{k: r[k] for k in ("starting", "ending", "net_profit", "trades",
                                     "max_drawdown_settled", "hedge_completion_rate")},
                "open_positions": len(r["open_positions"])}
    return {"status": "evaluated", "as_of": now, "universe": list(coins),
            "fee_scenario": fee_scenario, "fee_overrides": rates, "blocks": result,
            "warning": "Fixed presets, fresh $25 per block. Sampled books and assumed execution "
                       "do not establish real fills. Missing data can bias results."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--presets", nargs="+", choices=list(PRESETS))
    p.add_argument("--stresses", nargs="+", choices=list(STRESSES))
    p.add_argument("--fee-scenario", choices=("recorded", "current_category", "zero"),
                   default="recorded")
    a = p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        result = evaluate(db, time.time(), a.presets, a.stresses, fee_scenario=a.fee_scenario)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"status": result["status"], "output": a.output}))


if __name__ == "__main__":
    main()

"""Replay precommitted execution assumptions one factor at a time."""
import json
import math
from contextlib import closing
from itertools import groupby
from pathlib import Path

from polyreversal.continuous_history import inventory, open_source, select_markets, stream, SCENARIOS
from polyreversal.models import Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.simulator import Config

FACTORS = {"base": {}, "latency_only": {"latency": 3}, "depth_only": {"execution_depth": .5},
           "slippage_only": {"execution_slippage": .01}, "conservative": SCENARIOS["conservative"]}


def run(path):
    with closing(open_source(path)) as db:
        selected, _ = select_markets([inventory(db)])
        outcomes = {m:o for _,m,o,_,_,_ in selected}
        times = {m:t for _,m,_,t,_,_ in selected}
        checkpoints = {}
        for hour, group in groupby(stream(db, set(outcomes), 0), key=lambda e: math.floor(e[0]/3600)):
            rows = [Snapshot.parse(json.loads(p)) for _,_,_,p in group]
            for name, options in FACTORS.items():
                result = PrearmedHedgeSimulator(Config(**options)).run(rows, outcomes,
                    as_of=math.nextafter((hour+1)*3600., -math.inf), resolution_times=times,
                    checkpoint=checkpoints.get(name), save_checkpoint=True)
                checkpoints[name] = result["checkpoint"]
        results = {}
        for name, cp in checkpoints.items():
            result = PrearmedHedgeSimulator(Config(**FACTORS[name])).run([], outcomes,
                as_of=max(times.values())+1000, resolution_times=times, checkpoint=cp, save_checkpoint=True)
            results[name] = {"ending":result["ending"], "cash":result["cash"],
                "realized":sum(t["pnl"] for t in result["checkpoint"]["trades"]),
                "trades":len(result["checkpoint"]["trades"]), "open":len(result["open_positions"])}
    return {"configurations":FACTORS, "results":results,
            "note":"Single-factor changes from baseline are conditional effects and need not add to the joint effect."}


if __name__ == "__main__":
    result = run("data/historical-polyorderbooks-15m.sqlite")
    Path("reports/execution-factors.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(result["results"])

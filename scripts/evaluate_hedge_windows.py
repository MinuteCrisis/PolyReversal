"""Compare fixed hedge waiting windows using the same paper execution model."""
import json
import math
from contextlib import closing
from dataclasses import replace
from itertools import groupby
from pathlib import Path

from polyreversal.continuous_history import SCENARIOS, inventory, open_source, select_markets, stream
from polyreversal.historical_metrics import summarize
from polyreversal.models import Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.simulator import Config

WINDOWS = (60, 120, 180, 300, 450)


def run(path, scenario):
    with closing(open_source(path)) as db:
        selected, _ = select_markets([inventory(db)])
        outcomes = {m:o for _,m,o,_,_,_ in selected}
        times = {m:t for _,m,_,t,_,_ in selected}
        checkpoints = {}
        for hour, group in groupby(stream(db, set(outcomes), 0), key=lambda e: math.floor(e[0]/3600)):
            rows = [Snapshot.parse(json.loads(p)) for _,_,_,p in group]
            for window in WINDOWS:
                config = replace(Config(**SCENARIOS[scenario]), max_wait=window)
                result = PrearmedHedgeSimulator(config).run(rows, outcomes,
                    as_of=math.nextafter((hour+1)*3600., -math.inf), resolution_times=times,
                    checkpoint=checkpoints.get(window), save_checkpoint=True)
                checkpoints[window] = result["checkpoint"]
        start = min(x[4] for x in selected)
        end = max(max(times.values()), max(x[5] for x in selected)+60)+1
        results = {}
        for window in WINDOWS:
            config = replace(Config(**SCENARIOS[scenario]), max_wait=window)
            result = PrearmedHedgeSimulator(config).run([], outcomes, as_of=end,
                resolution_times=times, checkpoint=checkpoints[window], save_checkpoint=True)
            results[str(window)] = summarize(result, start, end, bootstrap=500)
        return {"status":"exploratory", "source":str(path), "scenario":scenario,
                "results":results, "warning":"Reused archive; no independent validation. Risk limits unchanged."}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=SCENARIOS, default="base")
    args = parser.parse_args()
    report = run("data/historical-polyorderbooks-15m.sqlite", args.scenario)
    Path("reports").mkdir(exist_ok=True)
    Path(f"reports/hedge-windows-{args.scenario}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name, r in report["results"].items():
        print(name, r["realized_net_pnl"], r["average_daily_realized_pnl"], r["closed_trades"])

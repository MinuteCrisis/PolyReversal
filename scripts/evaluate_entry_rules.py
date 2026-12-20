"""Compare predeclared entry thresholds on identical historical paper books."""
import json
import math
from contextlib import closing, ExitStack
from dataclasses import replace
from heapq import merge
from itertools import groupby
from pathlib import Path

from polyreversal.continuous_history import DEFAULT, SCENARIOS, inventory, open_source, select_markets, stream
from polyreversal.models import Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.simulator import Config
from polyreversal.historical_metrics import summarize

ENTRIES = (.10, .15, .20, .25)


def run(paths, entries=ENTRIES, scenario="base"):
    with ExitStack() as stack:
        dbs = [stack.enter_context(closing(open_source(path))) for path in paths]
        selected, _ = select_markets([inventory(db) for db in dbs])
        outcomes = {m:o for _,m,o,_,_,_ in selected}
        times = {m:t for _,m,_,t,_,_ in selected}
        ids = [set() for _ in dbs]
        for i,m,*_ in selected:
            ids[i].add(m)
        events = merge(*(stream(db, ids[i], i) for i,db in enumerate(dbs)), key=lambda e:e[:3])
        checkpoints = {}
        for hour, group in groupby(events, key=lambda e: math.floor(e[0]/3600)):
            rows = [Snapshot.parse(json.loads(p)) for _,_,_,p in group]
            for entry in entries:
                cfg = replace(Config(**SCENARIOS[scenario]), entry=entry)
                result = PrearmedHedgeSimulator(cfg).run(rows, outcomes,
                    as_of=math.nextafter((hour+1)*3600., -math.inf), resolution_times=times,
                    checkpoint=checkpoints.get(entry), save_checkpoint=True)
                checkpoints[entry] = result["checkpoint"]
        start = min(x[4] for x in selected)
        end = max(max(times.values()), max(x[5] for x in selected)+60)+1
        results = {}
        for entry in entries:
            result = PrearmedHedgeSimulator(replace(Config(**SCENARIOS[scenario]), entry=entry)).run([], outcomes,
                as_of=end, resolution_times=times, checkpoint=checkpoints[entry], save_checkpoint=True)
            results[str(entry)] = summarize(result, start, end, bootstrap=500)
        return {"status":"exploratory", "sources":list(map(str,paths)), "scenario":scenario, "results":results,
                "warning":"Previously inspected archive; thresholds are not independently validated. "
                          "Each rule starts at $25 with identical risk limits. No live orders."}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--combined", action="store_true")
    parser.add_argument("--scenario", choices=SCENARIOS, default="base")
    parser.add_argument("--output", default="reports/entry-rule-comparison.json")
    args = parser.parse_args()
    paths = [str(Path("data")/n) for n in DEFAULT] if args.combined else ["data/historical-polyorderbooks-15m.sqlite"]
    report = run(paths, scenario=args.scenario)
    Path("reports").mkdir(exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name, r in report["results"].items():
        print(name, r["realized_net_pnl"], r["average_daily_realized_pnl"], r["closed_trades"])

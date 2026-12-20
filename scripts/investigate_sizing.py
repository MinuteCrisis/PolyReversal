"""Instrument a copy of the frozen replay method for sizing diagnostics only."""
import argparse
import hashlib
import inspect
import json
import math
import textwrap
from collections import Counter
from contextlib import ExitStack, closing
from heapq import merge
from itertools import groupby
from pathlib import Path

from polyreversal.continuous_history import DEFAULT, inventory, open_source, select_markets, stream
from polyreversal.models import Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
import polyreversal.prearmed_hedge_simulator as frozen
from polyreversal.simulator import Config


def diagnostic_factory():
    source = textwrap.dedent(inspect.getsource(PrearmedHedgeSimulator.run))
    marker = '        if qty < max(s.minimum(side), s.minimum(opposite(side))):'
    replacement = '''        if qty < max(s.minimum(side), s.minimum(opposite(side))):
            record(ts, s.market, "diagnostic_minimum_quantity", quantity=qty,
                   minimum=max(s.minimum(side), s.minimum(opposite(side))),
                   equity=equity_value(), exposure=risk.exposure, target=max_target)'''
    if source.count(marker) != 1:
        raise RuntimeError("Frozen method changed; review diagnostic instrumentation")
    source = source.replace(marker, replacement, 1)
    namespace = dict(vars(frozen))
    exec(compile(source, "<diagnostic-prearmed>", "exec"), namespace)
    return type("DiagnosticPrearmed", (PrearmedHedgeSimulator,), {"run": namespace["run"]})


def run(paths):
    factory = diagnostic_factory()
    counts, markets, examples, other = Counter(), set(), [], Counter()
    checkpoint = None
    with ExitStack() as stack:
        dbs = [stack.enter_context(closing(open_source(p))) for p in paths]
        selected, _ = select_markets([inventory(db) for db in dbs])
        outcomes = {m:o for _,m,o,_,_,_ in selected}
        times = {m:t for _,m,_,t,_,_ in selected}
        ids = [set() for _ in paths]
        for i,m,*_ in selected:
            ids[i].add(m)
        events = merge(*(stream(db, ids[i], i) for i,db in enumerate(dbs)), key=lambda e:e[:3])
        for hour, group in groupby(events, key=lambda e: math.floor(e[0]/3600)):
            rows = [Snapshot.parse(json.loads(p)) for _,_,_,p in group]
            result = factory(Config()).run(rows, outcomes, as_of=math.nextafter((hour+1)*3600., -math.inf),
                resolution_times=times, checkpoint=checkpoint, save_checkpoint=True, audit=True)
            checkpoint = result["checkpoint"]
            for event in result["execution_audit"]:
                name = event["event"]
                if name == "diagnostic_minimum_quantity":
                    counts["snapshot_rejections"] += 1
                    if event["market"] not in markets:
                        markets.add(event["market"])
                        if len(examples) < 12:
                            examples.append(event)
                else:
                    other[name] += 1
        end = max(times.values())+1000
        result = factory(Config()).run([], outcomes, as_of=end, resolution_times=times,
                                       checkpoint=checkpoint, save_checkpoint=True)
    return {"source_paths": [str(p) for p in paths], "frozen_source_sha256":
            hashlib.sha256(Path(frozen.__file__).read_bytes()).hexdigest(),
            "selected_markets":len(selected), "unique_minimum_rejected_markets":len(markets),
            **counts, "examples":examples, "other_events":dict(other),
            "closed_trades":result["trades"], "ending":result["ending"], "cash":result["cash"],
            "realized":sum(t["pnl"] for t in result["checkpoint"]["trades"]),
            "note":"Diagnostic records every reached minimum-size branch. Earlier gates can prevent reaching it."}


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--db", nargs="+", default=[str(Path("data")/n) for n in DEFAULT])
    p.add_argument("--output", default="reports/sizing-investigation.json")
    a=p.parse_args()
    result=run(a.db)
    Path(a.output).write_text(json.dumps(result, indent=2),encoding="utf-8")
    print(result["unique_minimum_rejected_markets"], result.get("snapshot_rejections",0), result["ending"])

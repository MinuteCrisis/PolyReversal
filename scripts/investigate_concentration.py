"""Leave-one-coin/day-out reruns with continuous capital and fixed policies."""
import argparse
import json
import math
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path

from polyreversal.continuous_history import inventory, open_source, select_markets, stream, SCENARIOS
from polyreversal.models import Snapshot
from polyreversal.prearmed_hedge_simulator import PrearmedHedgeSimulator
from polyreversal.simulator import Config


def day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat()


def run(path):
    with closing(open_source(path)) as db:
        selected,_ = select_markets([inventory(db)])
        outcomes = {m:o for _,m,o,_,_,_ in selected}
        times = {m:t for _,m,_,t,_,_ in selected}
        events = stream(db,set(outcomes),0)
        variants = [("all",None,None)]
        # Universe is defined from metadata before running any portfolio.
        # Derive coin from slug for this archive, then validate against snapshots.
        coins = sorted({m.split("-")[0].upper() for m in outcomes})
        dates = sorted({day(start) for _,_,_,_,start,_ in selected})
        variants += [("coin:"+c,c,None) for c in coins]
        variants += [("day:"+d,None,d) for d in dates]
        checkpoints = {}
        for hour, group in groupby(events,key=lambda e:math.floor(e[0]/3600)):
            rows=[Snapshot.parse(json.loads(p)) for _,_,_,p in group]
            for name,coin,dt in variants:
                subset=[s for s in rows if s.coin != coin and day(s.start) != dt]
                for scenario,opts in SCENARIOS.items():
                    key=(name,scenario)
                    result=PrearmedHedgeSimulator(Config(**opts)).run(subset,outcomes,
                        as_of=math.nextafter((hour+1)*3600.,-math.inf),resolution_times=times,
                        checkpoint=checkpoints.get(key),save_checkpoint=True)
                    checkpoints[key]=result["checkpoint"]
        results={}
        for key,cp in checkpoints.items():
            result=PrearmedHedgeSimulator(Config(**SCENARIOS[key[1]])).run([],outcomes,
                as_of=max(times.values())+1000,resolution_times=times,checkpoint=cp,save_checkpoint=True)
            trades=result["checkpoint"]["trades"]
            results["/".join(key)]={"starting":25,"ending":result["ending"],
                "net":sum(t["pnl"] for t in trades),"trades":len(trades),
                "by_coin":dict(Counter())}
            for t in trades:
                c=results["/".join(key)]["by_coin"]
                c[t["coin"]]=c.get(t["coin"],0)+t["pnl"]
        return {"source":str(path),"variants":results,
                "note":"Each omission reruns the entire $25 portfolio. Day means market start UTC. "
                       "No policy is selected or retuned."}


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--db",default="data/historical-polyorderbooks-15m.sqlite")
    p.add_argument("--output",default="reports/leave-one-out.json")
    a=p.parse_args()
    r=run(a.db)
    Path(a.output).write_text(json.dumps(r,indent=2),encoding="utf-8")
    print("Completed",len(r["variants"]),"fixed-policy reruns")

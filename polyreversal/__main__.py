import argparse
import json
import logging
import sys
from dataclasses import replace
from pathlib import Path
from .store import Store
from .simulator import Config, Simulator
from .research import demo, optimize


def output(value, path=None):
    data = json.dumps(value, indent=2, allow_nan=False)
    if path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data, encoding="utf-8")
        print(f"Report written to {p}")
    else:
        print(data)


def main():
    parser = argparse.ArgumentParser(description="PolyReversal local research and paper trading")
    parser.add_argument("--db", default="data/polyreversal.sqlite")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("backtest", "optimize", "demo", "analyse", "evaluate-scores"):
        p = sub.add_parser(name)
        p.add_argument("--config", help="JSON strategy configuration")
        p.add_argument("--output")
        if name == "optimize":
            p.add_argument("--extended", action="store_true", help="Also search exits, wait times and scores")
    p = sub.add_parser("collect")
    p.add_argument("--interval", type=float, default=2)
    p.add_argument("--coins", default="BTC,ETH,SOL,XRP,DOGE,HYPE,BNB")
    p = sub.add_parser("stream")
    p.add_argument("--interval", type=float, default=2)
    p.add_argument("--coins", default="BTC,ETH,SOL,XRP,DOGE,HYPE,BNB")
    p = sub.add_parser("feed")
    p.add_argument("provider", choices=("binance", "chainlink"))
    p.add_argument("--coins", default="BTC")
    p = sub.add_parser("paper")
    p.add_argument("--config")
    p.add_argument("--interval", type=float, default=10)
    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=8765)
    sub.add_parser("resume")
    sub.add_parser("status")
    p = sub.add_parser("sizing")
    p.add_argument("--config")
    p.add_argument("--balances", default="15,25,50,100")
    p = sub.add_parser("compare-controller")
    p.add_argument("--config")
    p.add_argument("--as-of", type=float, help="Unix timestamp cutoff")
    p.add_argument("--output")
    p = sub.add_parser("import")
    p.add_argument("file", help="JSONL records with type market, snapshot or outcome")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = Config(**json.loads(Path(args.config).read_text(encoding="utf-8"))) if getattr(args, "config", None) else Config()
    if args.command == "evaluate-scores":
        from .analyser import evaluate_store_scores
        store = Store(args.db)
        try:
            output(evaluate_store_scores(store, config), args.output)
        finally:
            store.close()
    elif args.command in ("backtest", "optimize", "demo", "analyse"):
        if args.command == "demo":
            rows, outcomes = demo()
        else:
            store = Store(args.db)
            rows, outcomes = store.load()
            store.close()
            if not rows:
                parser.error("No resolved snapshots. Run collect and wait for markets to resolve.")
        if args.command == "analyse":
            from .analyser import analyse
            result = analyse(rows, outcomes, config)
        elif args.command == "optimize":
            result = optimize(rows, outcomes, config, args.extended)
        else:
            result = Simulator(config).run(rows, outcomes)
        if args.command == "demo":
            result["dataset"] = "SYNTHETIC DEMONSTRATION ONLY"
        output(result, args.output)
    elif args.command == "collect":
        from .collector import collect
        if args.interval < 1:
            parser.error("Collection interval must be at least one second")
        store = Store(args.db)
        try:
            collect(store, args.interval, tuple(x.strip().upper() for x in args.coins.split(",")))
        finally:
            store.close()
    elif args.command == "feed":
        import asyncio
        from .feeds import feed
        store = Store(args.db)
        try:
            asyncio.run(feed(store, args.provider, tuple(x.strip().upper() for x in args.coins.split(","))))
        finally:
            store.close()
    elif args.command == "stream":
        import asyncio
        from .stream import stream
        if args.interval < 1:
            parser.error("Stream interval must be at least one second")
        store = Store(args.db)
        try:
            asyncio.run(stream(store, args.interval, tuple(x.strip().upper() for x in args.coins.split(","))))
        finally:
            store.close()
    elif args.command == "paper":
        from .local import paper
        if args.interval < 1:
            parser.error("Paper interval must be at least one second")
        paper(args.db, config, args.interval)
    elif args.command == "serve":
        from .local import serve
        serve(args.db, args.port)
    elif args.command == "compare-controller":
        import time
        store = Store(args.db)
        rows, outcomes = store.load_all()
        times = store.resolution_times()
        store.close()
        cutoff = args.as_of if args.as_of is not None else time.time()
        rows = [s for s in rows if s.ts <= cutoff]
        if not rows:
            parser.error("No snapshots available for comparison")
        result = {}
        for mode in ("none", "drawdown"):
            r = Simulator(replace(config, controller=mode)).run(rows, outcomes, as_of=cutoff, resolution_times=times)
            result[mode] = {k: r[k] for k in ("ending", "cash", "net_profit", "trades",
                "max_drawdown_settled", "hedge_completion_rate", "controller")}
            result[mode]["open_positions"] = len(r["open_positions"])
        result["warning"] = "Open positions are carried at cost. Compare across unseen periods before choosing a policy."
        output(result, args.output)
    elif args.command == "sizing":
        from dataclasses import asdict
        from .sizing import limits
        values = [float(x) for x in args.balances.split(",")]
        output([{"equity": v, **asdict(limits(config, v, v))} for v in values])
    elif args.command == "import":
        from .models import Snapshot
        store = Store(args.db)
        try:
            count = 0
            for line in Path(args.file).read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                kind = row.pop("type")
                if kind == "market":
                    store.market(row)
                elif kind == "snapshot":
                    Snapshot.parse(row)
                    store.snapshot(row)
                elif kind == "outcome":
                    store.outcome(row["market"], row["outcome"])
                else:
                    raise ValueError(f"Unknown record type {kind}")
                count += 1
            print(f"Imported {count} records")
        finally:
            store.close()
    else:
        store = Store(args.db)
        if args.command == "resume":
            store.set_setting("stop", False)
            print("Paper replay enabled.")
        else:
            output({"stop": store.setting("stop", False), "paper": store.setting("paper_report")})
        store.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)

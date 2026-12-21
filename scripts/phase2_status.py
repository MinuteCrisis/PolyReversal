"""Read the saved phase-two evidence and forward report without running research."""
import argparse
import json
import time
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", default="reports/strategy-forward.json")
    p.add_argument("--comparison", default="docs/strategy-comparison.json")
    a = p.parse_args()
    comparison = json.loads(Path(a.comparison).read_text(encoding="utf-8-sig"))
    print("Strategy classifications")
    for row in comparison["strategies"]:
        if row["net_profit"] is not None:
            print(f"  {row['strategy_name']}: {row['net_profit']:+.4f} ({row['units']})")
    path = Path(a.report)
    if not path.exists():
        print("Forward journal has not published a report.")
        return
    report = json.loads(path.read_text(encoding="utf-8"))
    print(f"Forward report age {time.time()-report['watermark']:.0f}s")
    for name, model in report["models"].items():
        print(f"  {name}: ${model['ending']:.4f}, P&L ${model['net_profit']:+.4f}, "
              f"{model['trades']} closed, {model['eligible_signals']} signals")
    for seconds, checkpoint in report["horizons"].items():
        print(f"  {int(seconds)//86400}d checkpoint complete={checkpoint['complete']}")


if __name__ == "__main__":
    main()

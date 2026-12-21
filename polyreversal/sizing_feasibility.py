"""Read-only minimum-size diagnostics for the existing paper bot portfolios."""
import argparse
import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path


def evaluate(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        settings = {k:json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_settings','bot_report')")}
    configs = settings["bot_settings"]["variants"]
    report = settings["bot_report"]
    result = {}
    for name, model in report["models"].items():
        config = configs[name]
        risk = model.get("current_limits", {})
        if not risk:
            result[name] = {"status": "unknown"}
            continue
        price = config["entry"]
        unit = price+.05*price*(1-price)
        quantity = math.floor(100*min(risk["initial"]/unit, risk["exposure"]/(config["pair_target"]+.025)))/100
        result[name] = {"equity": model["ending"], "gross_max_shares": quantity,
            "five_share_minimum_possible_at_entry_cap": quantity >= 5,
            "note": "Ordinary sizing at entry cap, fee rate 0.05. Other gates and reservations can still block."}
    return {"updated": report["updated"], "models": result}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    Path(a.output).write_text(json.dumps(evaluate(a.db), indent=2), encoding="utf-8")

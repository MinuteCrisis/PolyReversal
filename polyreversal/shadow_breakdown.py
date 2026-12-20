"""Read-only realized P&L attribution for persistent paper shadows."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .pnl_breakdown import breakdown


def read(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        row = db.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if row is None:
            return {"status": "not_started", "models": {}}
        data = json.loads(row[0])
    models = {}
    for name, checkpoint in data["checkpoints"].items():
        summary = data["models"][name]
        models[name] = {**breakdown({**summary, "trade_details": checkpoint["trades"]}),
                        "open_positions": len(checkpoint["positions"]),
                        "closed_trades": len(checkpoint["trades"])}
    return {"status": "evaluated", "watermark": data["watermark"], "models": models}

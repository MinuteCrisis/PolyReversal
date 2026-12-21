"""Read-only reconstruction of baseline losses from recorded public books."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from polyreversal.models import Snapshot, max_buy_price, opposite
from polyreversal.simulator import Config


def audit(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        settings = {k:json.loads(v) for k,v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('bot_report','bot_settings')")}
        cfg = Config(**settings["bot_settings"]["variants"]["baseline"])
        trades = settings["bot_report"]["models"]["baseline"]["trade_details"]
        result = []
        for t in trades:
            if t["pnl"] >= 0:
                continue
            timeline = t.get("timeline", [])
            opened = next((e["ts"] for e in timeline if e["state"] == "WAITING_FOR_REVERSAL"), None)
            decision = next((e["ts"] for e in timeline if e["state"] == "FIRST_ORDER_PENDING"), None)
            row = db.execute("SELECT outcome FROM markets WHERE id=?", (t["market"],)).fetchone()
            books = [Snapshot.parse(json.loads(p)) for (p,) in db.execute(
                "SELECT payload FROM snapshots WHERE market=? ORDER BY ts", (t["market"],))]
            entry = next((s for s in reversed(books) if decision is not None and s.ts <= decision), None)
            qty = t.get("first_leg_shares", 0)
            target = max_buy_price(cfg.pair_target-t["first_leg_cost"]/qty, entry.fee_rate) if qty and entry else None
            trail = [s for s in books if opened is not None and opened <= s.ts < min(s.end, opened+cfg.max_wait)]
            quotes = [(s.ts, s.book(opposite(t["side"])).asks[0].price) for s in trail
                      if s.book(opposite(t["side"])).asks]
            result.append({"market":t["market"], "coin":t["coin"], "side":t["side"],
                "decision_ts":decision, "entry_ask":entry.book(t["side"]).asks[0].price if entry and entry.book(t["side"]).asks else None,
                "fills":t.get("fills", []), "entry_cost":t["first_leg_cost"], "quantity":qty,
                "hedge_target":target, "observed_opposite_min":min((p for _,p in quotes), default=None),
                "quote_count":len(quotes), "quotes_at_target":[ts for ts,p in quotes if target is not None and p <= target],
                "opposite_first_last":[quotes[0],quotes[-1]] if quotes else [],
                "outcome":row[0] if row else None, "timeline":timeline, "pnl":t["pnl"],
                "reason":t["reason"]})
        return {"records":result, "warning":"Observed quotes can miss crossings in gaps. Target touches alone do not prove fills."}


if __name__ == "__main__":
    out = Path("reports/current-loss-root-causes.json")
    out.parent.mkdir(exist_ok=True)
    result = audit("data/predictor-live.sqlite")
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(out, len(result["records"]))

"""Read-only executable markouts for hypothetical passive queue fills."""
import argparse
import json
import sqlite3
from pathlib import Path

from .models import Snapshot, fill_fee
from .maker_queue import simulate, dec


def markouts(orders, results, lookup, horizons=(5, 30, 60), tolerance=3):
    """lookup(market, asset, target, latest) returns a snapshot and token side."""
    if tolerance < 0 or any(h <= 0 for h in horizons):
        raise ValueError("Invalid markout horizon or tolerance")
    by_id = {o["id"]: o for o in orders}
    if len(by_id) != len(orders):
        raise ValueError("Order IDs must be unique")
    summary = {}
    for horizon in horizons:
        covered = missing = insufficient = 0
        covered_qty = total_qty = pnl = 0.0
        details = []
        for result in results:
            order = by_id[result["order_id"]]
            for fill in result["fills"]:
                qty = float(dec(fill["size"]))
                total_qty += qty
                target = fill["received_ms"]+horizon*1000
                found = lookup(order["market"], order["asset_id"], target, target+tolerance*1000)
                row = {"order_id": order["id"], "print_id": fill["print_id"], "size": qty}
                if not found:
                    missing += 1
                    details.append({**row, "status": "missing_book"})
                    continue
                snapshot, token_side = found
                # Mark a long at the bid and a short at the ask, across depth.
                buy_to_close = order["side"] == "SELL"
                book = snapshot.book(token_side)
                levels = book.asks if buy_to_close else book.bids
                remaining, value, fills = qty, 0.0, []
                for level in levels:
                    take = min(remaining, level.size)
                    if take > 0:
                        fills.append((level.price, take))
                        value += level.price*take
                        remaining -= take
                    if remaining <= 1e-9:
                        break
                if remaining > 1e-9:
                    insufficient += 1
                    details.append({**row, "status": "insufficient_depth"})
                    continue
                charge = fill_fee(fills, snapshot.fee_rate)
                entry = qty*float(dec(fill["price"]))
                profit = (entry-value if buy_to_close else value-entry)-charge
                covered += 1
                covered_qty += qty
                pnl += profit
                details.append({**row, "status": "covered", "mark_ts": snapshot.ts,
                                "net_markout": profit})
        summary[str(horizon)] = {"covered_fills": covered, "missing_book": missing,
            "insufficient_depth": insufficient, "covered_quantity": covered_qty,
            "total_quantity": total_qty, "net_markout": pnl,
            "net_per_covered_share": pnl/covered_qty if covered_qty else None, "details": details}
    return {"horizons_seconds": summary, "warning": "Hypothetical liquidation markout includes "
            "exit taker fees. Entry maker fees/rebates, latency and impact are unmodeled. "
            "Each fill uses book depth independently; missing coverage is excluded from P&L."}


def database_lookup(db):
    mappings = {}
    for market, payload in db.execute("SELECT id,payload FROM markets"):
        m = json.loads(payload)
        mappings[market] = {m.get("up_id"): "UP", m.get("down_id"): "DOWN"}

    def lookup(market, asset, target, latest):
        side = mappings.get(market, {}).get(asset)
        if not side:
            return None
        row = db.execute("SELECT payload FROM snapshots WHERE market=? AND ts>=? AND ts<=? "
                         "ORDER BY ts LIMIT 1", (market, target/1000, latest/1000)).fetchone()
        return (Snapshot.parse(json.loads(row[0])), side) if row else None
    return lookup


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True)
    p.add_argument("--prints-db", help="Optional separate public trade capture database")
    p.add_argument("--orders", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--side-is-aggressor", action="store_true")
    p.add_argument("--queue-multiplier", type=float, default=2)
    p.add_argument("--horizons", type=int, nargs="+", default=[5, 30, 60])
    p.add_argument("--tolerance", type=float, default=3)
    a = p.parse_args()
    orders = json.loads(Path(a.orders).read_text(encoding="utf-8"))
    with sqlite3.connect(Path(a.prints_db or a.db).resolve().as_uri()+"?mode=ro", uri=True) as prints_db:
        prints_db.row_factory = sqlite3.Row
        prints = [dict(r) for r in prints_db.execute("SELECT * FROM public_trade_prints")]
    with sqlite3.connect(Path(a.db).resolve().as_uri()+"?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        fills = simulate(orders, prints, a.side_is_aggressor, a.queue_multiplier)
        report = markouts(orders, fills, database_lookup(db), a.horizons, a.tolerance)
    report["side_is_aggressor"] = a.side_is_aggressor
    Path(a.output).write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

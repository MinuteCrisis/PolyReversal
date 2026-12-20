"""Build hypothetical passive hedge probes from saved paper entries and books."""
import argparse
import json
import sqlite3
from contextlib import closing
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from pathlib import Path

from .maker_queue import simulate
from .models import Snapshot, max_buy_price, opposite


def order_for(trade, market, payload, target=.90, lifetime=60):
    """Use only a book observed after entry and placement latency."""
    if not 0 < target < 1 or lifetime <= 0:
        raise ValueError("Invalid target or lifetime")
    entry = next((f for f in trade.get("fills", []) if f.get("leg") == "entry"), None)
    if not entry or entry["quantity"] <= 0:
        return None, "missing_entry"
    side = opposite(trade["side"])
    s = Snapshot.parse(payload)
    placed = int(s.ts*1000)
    expiry = int(min(s.end, entry["ts"]+lifetime)*1000)
    if s.ts <= entry["ts"] or placed >= expiry:
        return None, "expired"
    tick = payload.get("tick_"+side.lower())
    if tick is None or not market.get(side.lower()+"_id"):
        return None, "missing_tick_or_token"
    try:
        tick = Decimal(str(tick))
    except InvalidOperation:
        return None, "invalid_tick"
    if not tick.is_finite() or not 0 < tick < 1:
        return None, "invalid_tick"
    qty = entry["quantity"]
    limit = max_buy_price(target-trade["first_leg_cost"]/qty, s.fee_rate)
    price = (Decimal(str(limit))/tick).to_integral_value(rounding=ROUND_FLOOR)*tick
    book = s.book(side)
    if not 0 < price < 1 or not book.asks:
        return None, "no_limit_or_ask"
    if Decimal(str(book.asks[0].price)) <= price:
        return None, "marketable_at_placement"
    ahead = sum(Decimal(str(b.size)) for b in book.bids if Decimal(str(b.price)) == price)
    return {"id": s.market, "market": s.market, "asset_id": market[side.lower()+"_id"],
            "side": "BUY", "price": str(price), "size": str(qty),
            "displayed_ahead": str(ahead), "placed_ms": placed, "expires_ms": expiry}, "placed"


def run(source, shadow, target=.90, lifetime=60, latency=1):
    if latency <= 0:
        raise ValueError("Latency must be positive")
    uri = lambda p: Path(p).resolve().as_uri()+"?mode=ro"
    with closing(sqlite3.connect(uri(source), uri=True)) as db, \
            closing(sqlite3.connect(uri(shadow), uri=True)) as state:
        db.execute("BEGIN")
        saved = state.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
        if not saved:
            return {"status": "not_started"}
        trades = json.loads(saved[0])["checkpoints"]["prearmed"]["trades"]
        first = db.execute("SELECT min(received_ms) FROM public_trade_prints").fetchone()[0]
        if first is None:
            return {"status": "no_prints"}
        orders, reasons, scenarios = [], {}, {}
        for trade in trades:
            entry = next((f for f in trade.get("fills", []) if f.get("leg") == "entry"), None)
            if not entry or entry["ts"]*1000 < first:
                reasons["before_capture_or_missing_entry"] = reasons.get("before_capture_or_missing_entry", 0)+1
                continue
            row = db.execute("SELECT payload FROM markets WHERE id=?", (trade["market"],)).fetchone()
            book = db.execute("SELECT payload FROM snapshots WHERE market=? AND ts>=? "
                "ORDER BY ts LIMIT 1", (trade["market"], entry["ts"]+latency)).fetchone()
            if not row or not book:
                reasons["missing_book"] = reasons.get("missing_book", 0)+1
                continue
            order, reason = order_for(trade, json.loads(row[0]), json.loads(book[0]), target, lifetime)
            reasons[reason] = reasons.get(reason, 0)+1
            if order:
                orders.append(order)
        if not orders:
            return {"status": "insufficient_orders", "orders": [], "eligibility": reasons,
                    "scenarios": {}, "warning": "No eligible post-capture passive orders yet."}
        for interpretation in ("reported_side", "reversed_side"):
            for multiplier in (1, 2, 4):
                filled = 0.0
                full = partial = 0
                for order in orders:
                    db.row_factory = sqlite3.Row
                    prints = [dict(p) for p in db.execute(
                        "SELECT * FROM public_trade_prints WHERE asset_id=? AND timestamp_ms>? "
                        "AND timestamp_ms<? ORDER BY received_ms",
                        (order["asset_id"], order["placed_ms"], order["expires_ms"]))]
                    if interpretation == "reversed_side":
                        for p in prints:
                            p["side"] = "SELL" if p["side"] == "BUY" else "BUY"
                    probe = simulate([order], prints, side_is_aggressor=True,
                                     queue_multiplier=multiplier)[0]
                    qty = float(probe["filled"])
                    filled += qty
                    if qty >= float(order["size"])-1e-9:
                        full += 1
                    elif qty > 0:
                        partial += 1
                scenarios[f"{interpretation}/queue_x{multiplier}"] = {
                    "full": full, "partial": partial, "filled_shares": filled}
        return {"status": "evaluated", "orders": orders, "eligibility": reasons,
                "scenarios": scenarios, "warning": "Hypothetical static passive orders only. "
                "Both side interpretations are assumptions. Capture completeness, FIFO, "
                "cancellations and market impact are unverified. No portfolio P&L is inferred."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--shadow", default="data/prearmed-hedge-shadow.sqlite")
    p.add_argument("--target", type=float, default=.90)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    result = run(a.db, a.shadow, a.target)
    Path(a.output).write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "orders"}, indent=2))


if __name__ == "__main__":
    main()

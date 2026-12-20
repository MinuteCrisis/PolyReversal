"""Reconstruct remaining hedge quantity from recorded paper fills."""
from .models import max_buy_price, opposite


def inspect(trade, history, config, target_at=None):
    fills = trade.get("fills", [])
    entries = [f for f in fills if f.get("leg") == "entry"]
    if not entries:
        return {"status": "missing_fill_details"}
    opened = min(f["ts"] for f in entries)
    side = opposite(trade["side"])
    qty = sum(f["quantity"] for f in entries)
    cost = sum(f["notional"]+f["fee"] for f in entries)
    if qty <= 0:
        return {"status": "invalid_entry_quantity"}
    hedges = sorted((f for f in fills if f.get("leg") == "hedge"), key=lambda f: f["ts"])
    exits = sorted((f for f in fills if f.get("leg") == "exit"), key=lambda f: f["ts"])
    remaining = qty
    cursor = 0
    reductions = sorted(hedges+exits, key=lambda f: f["ts"])
    crossings = full = partial = 0
    for s in sorted(history, key=lambda s: s.ts):
        if not opened <= s.ts < min(opened+config.max_wait, s.end):
            continue
        while cursor < len(reductions) and reductions[cursor]["ts"] <= s.ts:
            remaining -= reductions[cursor]["quantity"]
            cursor += 1
        if remaining <= 1e-8:
            break
        target = target_at(s.ts-opened) if target_at else config.pair_target
        limit = max_buy_price(target-cost/qty, s.fee_rate)
        if not s.book(side).asks or s.book(side).asks[0].price > limit or limit <= 0:
            continue
        crossings += 1
        executable, _ = s.book(side).fill(remaining, limit)
        if executable >= remaining-1e-8:
            full += 1
        elif executable > 0:
            partial += 1
    return {"status": "evaluated", "entry_quantity": qty,
            "hedged_quantity": sum(f["quantity"] for f in hedges),
            "sold_quantity": sum(f["quantity"] for f in exits),
            "remaining_quantity": max(0, qty-sum(f["quantity"] for f in reductions)), "quote_crossings": crossings,
            "full_remaining_depth": full, "partial_remaining_depth": partial,
            "scope": "Observed depth at each quote, without latency or queue guarantees."}

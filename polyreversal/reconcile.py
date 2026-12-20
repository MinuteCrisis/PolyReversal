"""Reconcile paper portfolio cash, cost-basis equity and recorded fills."""


def reconcile(model, tolerance=1e-6):
    trades = model["trade_details"]
    positions = model["open_positions"]
    errors = []
    checks = 0
    def equal(label, actual, expected):
        nonlocal checks
        checks += 1
        if abs(actual-expected) > tolerance + 1e-9*max(abs(actual), abs(expected)):
            errors.append({"check": label, "actual": actual, "expected": expected})

    closed = sum(t["pnl"] for t in trades)
    open_spend = sum(p["cost"]+p["hedge_cost"] for p in positions)
    proceeds = sum(p["proceeds"] for p in positions)
    expected_cash = model["starting"]+closed-open_spend+proceeds
    equal("cash", model["cash"], expected_cash)
    open_cost = 0.0
    for p in positions:
        qty, original = p["qty"], p["original_qty"]
        if qty < -tolerance or qty > original+tolerance or p["hedged"] > qty+tolerance:
            errors.append({"check": "position_quantity", "market": p["market"]})
        open_cost += (p["cost"]*qty/original if original > 0 else 0) + p["hedge_cost"]
    equal("equity_at_cost", model["ending"], model["cash"]+open_cost)
    equal("net_pnl", model["net_profit"], model["ending"]-model["starting"])
    fill_records = legacy_records = 0
    for t in trades:
        fills = t.get("fills")
        if not fills:
            legacy_records += 1
            continue
        fill_records += 1
        for leg, field in (("entry", "first_leg_cost"), ("hedge", "hedge_cost")):
            actual = sum(f["notional"]+f["fee"] for f in fills if f["leg"] == leg)
            equal(t["market"]+":"+leg, actual, t[field])
    return {"status": "passed" if not errors else "failed", "checks": checks,
            "closed_trades_with_fill_details": fill_records,
            "closed_trades_without_fill_details": legacy_records, "errors": errors,
            "note": "Legacy trades without fill details are checked through portfolio balances only."}

"""Research-only prearmed replay with worst-case daily exposure accounting.

Only displayed marketable depth is filled; passive queue fills are excluded.
"""
from dataclasses import asdict
from collections import defaultdict
from datetime import datetime, timezone
from math import floor
import hashlib
import json
from .simulator import Config, Position, report
from .models import fee, fill_fee, opposite, Snapshot, max_buy_price
from .features import score
from .sizing import limits
from .controller import drawdown_scale
from .liquidity import LiquidityLedger


def scheduled_target(initial, elapsed):
    if elapsed >= 180:
        return max(initial, .97)
    if elapsed >= 120:
        return max(initial, .95)
    if elapsed >= 60:
        return max(initial, .90)
    return initial


def worst_case_loss(position):
    if position.original_qty <= 0:
        return position.entry_budget
    return max(0.0, position.cost + position.hedge_cost - position.proceeds - min(position.qty, position.hedged))


def within_daily_budget(cap, realized, exposure, proposed):
    """Limit both remaining daily loss and total carryable loss exposure."""
    if min(cap, exposure, proposed) < 0:
        raise ValueError("Risk amounts must be nonnegative")
    return proposed + exposure <= min(cap, cap + realized) + 1e-9


class ExperimentalPrearmedRisk:
    # Preserve the original gross-pair cap unless a research subclass opts in.
    loss_sized = False

    def quantity_cap(self, risk, price, fee_rate, target):
        if self.loss_sized:
            return risk.exposure / (price + fee(1, price, fee_rate))
        return risk.exposure / (target + fee_rate/2)

    """Snapshot replay. Orders execute only on a later eligible observation."""
    def __init__(self, config=Config(), predictor=None, sequence=None):
        self.prearm = True
        self.relax = True
        self.c = config
        self.predictor = predictor
        self.sequence = sequence
        if sequence is not None:
            if predictor is not None or sequence.get("mode") != "research_shadow_only":
                raise ValueError("Sequential research requires a separate shadow policy")
            if config != Config(max_age=sequence["settings"]["max_age"]):
                raise ValueError("Sequential policy configuration differs from replay")
        if predictor is not None:
            saved = predictor.get("config", {})
            optional_fields = {"allocation_mode", "allocation_strength", "allocation_gain", "allocation_min",
                               "entry_filter", "ev_half_life", "ev_min_samples", "ev_prior", "ev_z",
                               "execution_slippage", "execution_depth"}
            expected = {k:v for k,v in asdict(config).items() if k not in optional_fields or k in saved}
            if saved != expected:
                raise ValueError("Predictor configuration differs from replay configuration")
            if not 0 <= predictor["threshold"] <= 1:
                raise ValueError("Invalid predictor threshold")

    def run(self, snapshots, outcomes, as_of=None, resolution_times=None, checkpoint=None,
            save_checkpoint=False, audit=False):
        c = self.c
        cross = None
        sequence_reference = []
        sequence_id = (hashlib.sha256(json.dumps(self.sequence, sort_keys=True).encode()).hexdigest()
                       if self.sequence is not None else None)
        if checkpoint and checkpoint.get("sequence_id") != sequence_id:
            raise ValueError("Checkpoint sequence policy differs from replay")
        if self.sequence is not None:
            snapshots = list(snapshots)
            if self.sequence["settings"]["cross_asset"]:
                from .sequential_research import ReferenceIndex
                sequence_reference = list((checkpoint or {}).get("sequence_reference", []))
                sequence_reference.extend((s.coin, s.ts, s.underlying, s.reference_source)
                                          for s in snapshots if s.underlying is not None)
                cross = ReferenceIndex(sequence_reference)
        previous = checkpoint or {}
        watermark = previous.get("watermark", float("-inf"))
        cash = previous.get("cash", c.balance)
        positions = {k: Position(**v) for k, v in previous.get("positions", {}).items()}
        seen = set(previous.get("seen", []))
        history = defaultdict(list, {k: [Snapshot.parse(v) for v in values]
                                      for k, values in previous.get("history", {}).items()})
        trades, equity = previous.get("trades", []), previous.get("equity", [])
        daily = defaultdict(float)
        daily.update(previous.get("daily", {}))
        liquidity = LiquidityLedger()
        liquidity.used = {(x["market"], x["side"], x["buy"]): {float(p): q for p,q in x["levels"]}
                          for x in previous.get("liquidity", [])}
        day_open = previous.get("day_open", {}).copy()
        peak_equity = previous.get("peak_equity", c.balance)
        scale = 1.0
        prior = defaultdict(lambda: [0, 0])
        prior.update(previous.get("prior", {}))
        allocation_stats = {k: list(v) for k,v in previous.get("allocation_stats", {}).items()}
        ev_stats = {k: list(v) for k,v in previous.get("ev_stats", {}).items()}
        execution_audit = []

        def record(ts, market, event, **details):
            if audit:
                execution_audit.append({"ts": ts, "market": market, "event": event, **details})

        def remaining_reserve(p, rate):
            if p.original_qty <= 0:
                return 0
            unhedged = max(0, p.qty-p.hedged)
            return max(0, unhedged*(1+rate/4-p.cost/p.original_qty))

        def budget_allows(day, risk, amount, exclude=None):
            exposure = sum(worst_case_loss(p) for p in positions.values() if p is not exclude)
            cap = min(c.daily_loss, risk.daily_loss)
            # Do not recycle intraday gains into exposure that could breach
            # tomorrow's cap if positions carry across the UTC boundary.
            return within_daily_budget(cap, daily[day], exposure, amount)

        def projected_exposure(exclude=None):
            return sum(worst_case_loss(p) for p in positions.values() if p is not exclude)

        def equity_value():
            # Keep unsold shares at acquisition cost and account for partial exits.
            return max(0, cash + sum(p.cost * p.qty / p.original_qty + p.hedge_cost
                       for p in positions.values() if p.original_qty > 0))
        # Settlement is processed at expiry, after all pre-expiry snapshots.
        events = [(s.ts, 1, i, s) for i, s in enumerate(snapshots)]
        ends = {s.market: s.end for s in snapshots}
        ends.update({k: p.end for k, p in positions.items()})
        resolution_times = resolution_times or {}
        events += [(max(end+c.settlement_delay, resolution_times.get(market, 0),
                        watermark + 0.000001 if market in positions else watermark), 0, i, market)
                   for i, (market, end) in enumerate(ends.items())]
        events.sort(key=lambda e: e[:3])
        events = [e for e in events if e[0] > watermark]
        if as_of is not None:
            events = [e for e in events if e[0] <= as_of and (e[1] != 0 or e[3] in outcomes)]

        def finish(p, ts, payout, reason):
            nonlocal cash
            cash += payout
            pnl = p.proceeds + payout - p.cost - p.hedge_cost
            completed_pair = p.hedged >= p.original_qty-1e-8
            record(ts, p.market, "completed", reason=reason, payout=payout, pnl=pnl,
                   first_cost=p.cost, hedge_cost=p.hedge_cost, proceeds=p.proceeds)
            daily[datetime.fromtimestamp(ts, timezone.utc).date().isoformat()] += pnl
            p.transition("COMPLETED", ts)
            trades.append({"market": p.market, "coin": p.coin, "side": p.side,
                           "pnl": pnl, "reason": reason, "completed_pair": completed_pair,
                           "entry_equity": p.entry_equity, "initial_budget_limit": p.entry_budget,
                           "exposure_limit": p.exposure_limit, "first_leg_cost": p.cost, "risk_scale": p.risk_scale,
                           "first_leg_shares": p.original_qty, "hedge_cost": p.hedge_cost,
                           "timeline": p.timeline, "fills": p.fills})
            prior[p.coin][0] += int(completed_pair)
            prior[p.coin][1] += 1
            if c.allocation_mode == "adaptive":
                from .allocation import record_return
                record_return(allocation_stats, p.coin, pnl, p.cost+p.hedge_cost)
            if c.entry_filter == "ev":
                from .ev_gate import observe
                observe(ev_stats, p.coin, ts, pnl, p.cost+p.hedge_cost, c.ev_half_life)
            positions.pop(p.market, None)
            equity.append((ts, equity_value()))

        def buy(p, s, hedge=False, limit=None):
            nonlocal cash
            side = opposite(p.side) if hedge else p.side
            wanted = p.qty-p.hedged if hedge else p.requested
            if wanted + 1e-9 < s.minimum(side):
                record(s.ts, s.market, "rejected", reason="minimum_order_quantity", hedge=hedge)
                return 0
            limit = limit if limit is not None else p.limit
            q, _, raw_fills = liquidity.quote(s.market, side, s.book(side), wanted,
                limit-c.execution_slippage, depth_fraction=c.execution_depth)
            if q <= 0:
                asks = s.book(side).asks
                reason = ("missing_asks" if not asks else "ask_moved_above_limit"
                          if asks[0].price > limit-c.execution_slippage else "no_executable_depth")
                record(s.ts, s.market, "rejected", reason=reason, hedge=hedge,
                       limit=limit, requested=wanted)
                return 0
            fills = [(price+c.execution_slippage, qty) for price, qty in raw_fills]
            value = sum(price*qty for price, qty in fills)
            charge = fill_fee(fills, s.fee_rate)
            # Do not spend cash reserved for other positions or the minimum reserve.
            day = datetime.fromtimestamp(s.ts, timezone.utc).date().isoformat()
            risk = limits(c, equity_value(), day_open[day])
            available = cash - risk.reserve - sum(x.reserved for x in positions.values() if x is not p)
            if not self.loss_sized and hedge and value + charge > p.exposure_limit - p.cost - p.hedge_cost + 1e-9:
                record(s.ts, s.market, "rejected", reason="position_exposure_limit", hedge=hedge)
                return 0
            # Hedge costs can exceed the additional guaranteed redemption.
            projected = (max(0.0, p.cost + p.hedge_cost + value + charge - p.proceeds
                             - min(p.qty, p.hedged + q)) if hedge else value + charge)
            if self.loss_sized and projected > p.exposure_limit + 1e-9:
                record(s.ts, s.market, "rejected", reason="position_worst_case_limit", hedge=hedge)
                return 0
            reducing_hedge = hedge and projected <= worst_case_loss(p) + 1e-9
            if not reducing_hedge and not budget_allows(day, risk, projected, exclude=p):
                record(s.ts, s.market, "daily_exposure_blocked_fill", hedge=hedge,
                       projected_loss=projected, other_exposure=projected_exposure(p),
                       daily_realized=daily[day], daily_limit=risk.daily_loss)
                return 0
            if value + charge > available + 1e-9:
                record(s.ts, s.market, "rejected", reason="cash_limit", hedge=hedge)
                return 0
            cash -= value + charge
            liquidity.commit(s.market, side, raw_fills)
            p.fills.append({"ts": s.ts, "action": "buy", "side": side,
                            "leg": "hedge" if hedge else "entry", "quantity": q,
                            "notional": value, "fee": charge,
                            "levels": [[price, quantity] for price, quantity in fills]})
            record(s.ts, s.market, "hedge_fill" if hedge else "entry_fill",
                   quantity=q, notional=value, fee=charge)
            if hedge:
                p.hedged += q
                p.hedge_cost += value + charge
                p.reserved = remaining_reserve(p, s.fee_rate)
            else:
                p.qty += q
                p.original_qty += q
                p.cost += value + charge
                p.reserved = max(0, p.reserved - value - charge)
            return q

        for ts, kind, _, item in events:
            peak_equity = max(peak_equity, equity_value())
            scale = (drawdown_scale(equity_value(), peak_equity, c.controller_drawdown, c.controller_min_scale)
                     if c.controller == "drawdown" else 1.0)
            day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
            if day not in day_open:
                day_open[day] = equity_value()
            if kind == 0:
                p = positions.get(item)
                if not p:
                    continue
                if p.qty == 0:
                    positions.pop(item)
                    continue
                outcome = outcomes.get(item)
                if outcome not in ("UP", "DOWN"):
                    raise ValueError(f"Missing resolved outcome for {item}")
                payout = p.hedged + (p.qty-p.hedged if p.side == outcome else 0)
                finish(p, ts, payout, "pair" if p.hedged >= p.qty-1e-8 else "settlement")
                continue
            s = item
            liquidity.observe(s.market, "UP", s.up)
            liquidity.observe(s.market, "DOWN", s.down)
            h = history[s.market]
            h.append(s)
            p = positions.get(s.market)
            if p:
                if p.state in ("FIRST_ORDER_PENDING", "HEDGE_ORDER_PENDING", "EXIT_PENDING") and ts-p.due > c.max_age:
                    if p.state == "FIRST_ORDER_PENDING":
                        record(ts, s.market, "entry_expired", reason="execution_snapshot_expired",
                               due=p.due, age=ts-p.due)
                        positions.pop(s.market)
                        continue
                    p.transition("WAITING_FOR_REVERSAL", ts)
                if p.state == "FIRST_ORDER_PENDING" and ts >= p.due:
                    q = buy(p, s)
                    if q <= 0:
                        record(ts, s.market, "entry_unfilled")
                        positions.pop(s.market)
                        continue
                    p.opened = ts
                    # Release the unused entry and hedge reservation after a partial fill.
                    p.reserved = remaining_reserve(p, s.fee_rate)
                    p.transition("WAITING_FOR_REVERSAL", ts)
                elif p.state == "HEDGE_ORDER_PENDING" and ts >= p.due:
                    q = buy(p, s, True, p.limit)
                    if q <= 0:
                        record(ts, s.market, "hedge_unfilled")
                    p.transition("WAITING_FOR_REVERSAL", ts)
                    if p.qty-p.hedged <= 1e-8:
                        finish(p, ts, p.qty, "pair")
                        continue
                elif p.state == "EXIT_PENDING" and ts >= p.due:
                    q, _, raw_fills = (liquidity.quote(s.market, p.side, s.book(p.side),
                                                      p.qty-p.hedged, c.execution_slippage, buy=False,
                                                      depth_fraction=c.execution_depth)
                        if p.qty-p.hedged+1e-9 >= s.minimum(p.side) else (0, 0, []))
                    if q:
                        liquidity.commit(s.market, p.side, raw_fills, buy=False)
                        fills = [(price-c.execution_slippage, qty) for price, qty in raw_fills]
                        value = sum(price*qty for price, qty in fills)
                        charge = fill_fee(fills, s.fee_rate)
                        cash += value-charge
                        p.fills.append({"ts": ts, "action": "sell", "side": p.side,
                                        "leg": "exit", "quantity": q, "notional": value,
                                        "fee": charge,
                                        "levels": [[price, quantity] for price, quantity in fills]})
                        p.proceeds += value-charge
                        p.qty -= q
                        p.reserved = remaining_reserve(p, s.fee_rate)
                    if p.qty-p.hedged <= 1e-8:
                        finish(p, ts, p.hedged, "risk_exit")
                        continue
                    p.transition("WAITING_FOR_REVERSAL", ts)
                if p.state == "WAITING_FOR_REVERSAL":
                    if c.exit_policy == "hold" and ts-p.opened >= c.max_wait:
                        p.transition("HOLD_TO_SETTLEMENT", ts)
                        continue
                    elapsed = ts-p.opened
                    target_age = max(0, elapsed-c.latency) if self.prearm else elapsed
                    pair_target = scheduled_target(c.pair_target, target_age) if self.relax else c.pair_target
                    target = max_buy_price(pair_target - p.cost/p.original_qty, s.fee_rate)
                    opp = s.book(opposite(p.side))
                    if (ts-p.opened < c.max_wait and opp.asks
                            and opp.asks[0].price <= target and target > 0):
                        if self.prearm:
                            if ts >= p.opened+c.latency:
                                p.limit = target
                                record(ts, s.market, "prearmed_hedge_cross", limit=target)
                                q = buy(p, s, True, target)
                                if q and p.qty-p.hedged <= 1e-8:
                                    finish(p, ts, p.qty, "pair")
                                    continue
                        else:
                            p.limit = target
                            p.due = ts+c.latency
                            p.transition("HEDGE_ORDER_PENDING", ts)
                            record(ts, s.market, "hedge_requested", limit=target)
                    elif (ts-p.opened >= c.max_wait or s.end-ts <= max(c.latency*2, 2)
                          or (s.book(p.side).bids and s.book(p.side).bids[0].price <= c.stop_bid)):
                        if c.exit_policy == "sell":
                            p.due = ts+c.latency
                            p.transition("EXIT_PENDING", ts)
                        elif c.exit_policy == "hedge" and opp.asks:
                            p.limit = max_buy_price(1+c.max_pair_loss-p.cost/p.original_qty, s.fee_rate)
                            if p.limit <= 0:
                                continue
                            p.due = ts+c.latency
                            p.transition("HEDGE_ORDER_PENDING", ts)
                continue
            risk = limits(c, equity_value(), day_open[day], scale)
            candidates = [(s.book(side).asks[0].price, side) for side in ("UP", "DOWN")
                          if s.book(side).asks and s.book(side).asks[0].price <= c.entry]
            if not candidates:
                record(ts, s.market, "rejected", reason="no_qualifying_entry")
                continue
            price, side = min(candidates)
            reasons = []
            if s.market in seen:
                reasons.append("previously_seen_market")
            if s.end-ts < c.min_remaining:
                reasons.append("insufficient_remaining_time")
            if len(positions) >= c.max_positions:
                reasons.append("position_count_limit")
            if risk.initial <= 0 or risk.exposure <= 0:
                reasons.append("zero_risk_capacity")
            if daily[day] <= -min(c.daily_loss, risk.daily_loss):
                reasons.append("daily_realized_loss_limit")
            if reasons:
                record(ts, s.market, "rejected", reason=reasons[0], reasons=reasons,
                       daily_realized=daily[day], daily_limit=risk.daily_loss)
                continue
            if c.entry_filter == "ev":
                from .ev_gate import allows
                if not allows(ev_stats, s.coin, ts, c.ev_half_life, c.ev_min_samples,
                              c.ev_prior, c.ev_z):
                    record(ts, s.market, "rejected", reason="ev_gate")
                    continue
            wins, total = prior[s.coin]
            if score(h, side, (wins+1)/(total+2))[0] < c.min_score:
                record(ts, s.market, "rejected", reason="score_threshold")
                continue
            if self.predictor is not None:
                from .predictor import features, policy_probability
                probability = policy_probability(self.predictor, features(h, side, c))
                if probability < self.predictor["threshold"]:
                    # The research model evaluates the first eligible signal per market.
                    seen.add(s.market)
                    record(ts, s.market, "rejected", reason="predictor_threshold")
                    continue
            if self.sequence is not None:
                from .sequential_research import decision
                probability = decision(h, side, self.sequence, c, cross)
                if probability is None:
                    record(ts, s.market, "rejected", reason="sequence_unavailable")
                    continue
                record(ts, s.market, "sequential_shadow_score", probability=probability)
                if probability < self.sequence["threshold"]:
                    record(ts, s.market, "rejected", reason="sequence_threshold")
                    continue
            unit = price + fee(1, price, s.fee_rate)
            allocation = 1.0
            if c.allocation_mode == "adaptive":
                from .allocation import allocation_scale
                allocation = allocation_scale(allocation_stats, s.coin, c.allocation_strength,
                                              c.allocation_gain, c.allocation_min, 1.0)
            entry_budget = risk.initial*allocation
            max_target = scheduled_target(c.pair_target, c.max_wait) if self.relax else c.pair_target
            qty = min(entry_budget/unit, self.quantity_cap(risk, price, s.fee_rate, max_target))
            qty = floor(qty*100 + 1e-9)/100
            if qty < max(s.minimum(side), s.minimum(opposite(side))):
                record(ts, s.market, "rejected", reason="minimum_order_quantity", quantity=qty)
                continue
            budget = qty*unit
            # Reserve the worst-case complementary purchase including a fee buffer.
            if not budget_allows(day, risk, budget):
                record(ts, s.market, "rejected", reason="daily_worst_case_exposure",
                       proposed_loss=budget, other_exposure=projected_exposure(),
                       daily_realized=daily[day], daily_limit=risk.daily_loss)
                continue
            reserve = qty * (1-price + s.fee_rate/4)
            committed = sum(x.reserved for x in positions.values())
            if cash-risk.reserve-committed < budget+reserve:
                record(ts, s.market, "rejected", reason="capital_reservation",
                       cash=cash, committed=committed, required=budget+reserve)
                continue
            p = Position(s.market, s.coin, side, s.end, due=ts+c.latency,
                         requested=qty, limit=price, reserved=reserve+budget, exposure_limit=risk.exposure,
                         entry_equity=equity_value(), entry_budget=budget, risk_scale=scale*allocation)
            p.transition("FIRST_ORDER_PENDING", ts)
            record(ts, s.market, "entry_requested", side=side, quantity=qty, limit=price)
            positions[s.market] = p
            seen.add(s.market)
        if positions and as_of is None:
            raise ValueError("Unsettled positions remain")
        result = report(trades, equity, c.balance, equity_value(), daily)
        result["cash"] = cash
        result["sizing_mode"] = c.sizing_mode
        peak_equity = max(peak_equity, equity_value())
        scale = (drawdown_scale(equity_value(), peak_equity, c.controller_drawdown, c.controller_min_scale)
                 if c.controller == "drawdown" else 1.0)
        result["controller"] = {"mode": c.controller, "scale": scale, "peak_equity": peak_equity}
        report_day = (datetime.fromtimestamp(as_of, timezone.utc).date().isoformat()
                      if as_of is not None else (day if events else None))
        result["current_limits"] = vars(limits(c, equity_value(),
                                               day_open.get(report_day, equity_value()), scale))
        result["open_positions"] = [asdict(p) for p in positions.values()]
        if audit:
            result["execution_audit"] = execution_audit
        if save_checkpoint:
            if as_of is None:
                raise ValueError("Checkpoint requires an as_of watermark")
            active = {k for k, h in history.items() if h and h[-1].end > as_of} | set(positions)
            def feature_row(s):
                if self.sequence is not None:
                    return asdict(s)
                return {"market": s.market, "coin": s.coin, "ts": s.ts, "start": s.start, "end": s.end,
                        "fee_rate": s.fee_rate, "underlying": s.underlying, "opening": s.opening,
                        "reference_source": s.reference_source, "volume": s.volume,
                        "min_up": s.min_up, "min_down": s.min_down,
                        "up": {"asks": [], "bids": []}, "down": {"asks": [], "bids": []}}
            result["checkpoint"] = {
                "watermark": as_of, "cash": cash, "positions": {k: asdict(p) for k,p in positions.items()},
                "seen": sorted(seen & active),
                "history": {k: [feature_row(s) for s in history[k]] for k in active if k in history},
                "liquidity": [{"market": k[0], "side": k[1], "buy": k[2], "levels": list(v.items())}
                              for k,v in liquidity.used.items() if k[0] in active],
                "day_open": day_open, "daily": dict(daily), "prior": dict(prior),
                "trades": trades, "equity": equity, "peak_equity": peak_equity,
                "allocation_stats": allocation_stats, "ev_stats": ev_stats}
            if self.sequence is not None:
                result["checkpoint"]["sequence_id"] = sequence_id
                result["checkpoint"]["sequence_reference"] = [
                    r for r in sequence_reference if as_of-75 <= r[1] <= as_of]
        return result




class LossSizedPrearmedRisk(ExperimentalPrearmedRisk):
    """Research-only sizing by worst-case loss, with cash reserved for hedging."""
    loss_sized = True

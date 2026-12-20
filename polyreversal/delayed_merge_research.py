"""Research fork of prearmed replay with delayed complete-set release."""
from dataclasses import asdict
from collections import defaultdict
from datetime import datetime, timezone
from math import floor, isfinite
from heapq import heapify, heappop, heappush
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


class DelayedMergeSimulator:
    """Snapshot replay. Orders execute only on a later eligible observation."""
    def __init__(self, config=Config(), predictor=None, sequence=None, merge_delay=0, entry_policy=None,
                 size_to_initial_target=False, payoff_policy=None):
        if not isfinite(merge_delay) or merge_delay < 0:
            raise ValueError("Invalid merge delay")
        self.merge_delay = merge_delay
        self.entry_policy = entry_policy
        self.payoff_policy = payoff_policy
        self.size_to_initial_target = size_to_initial_target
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
        settings = [self.merge_delay, self.entry_policy]
        if self.size_to_initial_target:
            settings.append("initial_target_sizing")
        if self.payoff_policy is not None:
            settings.append({"payoff_policy": self.payoff_policy})
        research_id = (hashlib.sha256(json.dumps(settings,
                         sort_keys=True).encode()).hexdigest()
                       if self.merge_delay or self.entry_policy is not None or self.size_to_initial_target
                       or self.payoff_policy is not None else None)
        if checkpoint and checkpoint.get("research_id") != research_id:
            raise ValueError("Checkpoint research settings differ from replay")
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
        blocked_candidates = set()

        def record(ts, market, event, **details):
            if audit:
                execution_audit.append({"ts": ts, "market": market, "event": event, **details})

        def blocked(ts, market, reason):
            key = (market, reason)
            if audit and key not in blocked_candidates:
                blocked_candidates.add(key)
                record(ts, market, "candidate_blocked", reason=reason)

        def remaining_reserve(p, rate):
            if p.original_qty <= 0:
                return 0
            unhedged = max(0, p.qty-p.hedged)
            return max(0, unhedged*(1+rate/4-p.cost/p.original_qty))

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

        # Pending merges survive checkpoint boundaries. Settlement can release
        # collateral first if the market resolves before a merge confirms.
        serial = len(ends) + len(events) + 1
        for p in positions.values():
            if p.state in ("MERGE_PENDING", "MERGE_EXIT_PENDING") and p.due > watermark and (as_of is None or p.due <= as_of):
                events.append((p.due, 2, serial, p.market))
                serial += 1
        heapify(events)

        def complete_pair(p, ts, payout, reason):
            nonlocal serial
            if self.merge_delay == 0:
                finish(p, ts, payout, reason)
                return
            p.reserved = 0
            p.due = ts + self.merge_delay
            p.transition("MERGE_PENDING" if reason == "pair" else "MERGE_EXIT_PENDING", ts)
            if as_of is None or p.due <= as_of:
                heappush(events, (p.due, 2, serial, p.market))
                serial += 1

        def buy(p, s, hedge=False, limit=None):
            nonlocal cash
            side = opposite(p.side) if hedge else p.side
            wanted = p.qty-p.hedged if hedge else p.requested
            if wanted + 1e-9 < s.minimum(side):
                return 0
            limit = limit if limit is not None else p.limit
            if hedge and self.size_to_initial_target:
                remaining = p.qty-p.hedged
                limit = min(limit, max_buy_price((p.exposure_limit-p.cost-p.hedge_cost)/remaining, s.fee_rate))
                if limit <= 0:
                    return 0
            q, _, raw_fills = liquidity.quote(s.market, side, s.book(side), wanted,
                limit-c.execution_slippage, depth_fraction=c.execution_depth)
            if q <= 0:
                return 0
            fills = [(price+c.execution_slippage, qty) for price, qty in raw_fills]
            value = sum(price*qty for price, qty in fills)
            charge = fill_fee(fills, s.fee_rate)
            # Do not spend cash reserved for other positions or the minimum reserve.
            day = datetime.fromtimestamp(s.ts, timezone.utc).date().isoformat()
            risk = limits(c, equity_value(), day_open[day])
            available = cash - risk.reserve - sum(x.reserved for x in positions.values() if x is not p)
            if hedge and value + charge > p.exposure_limit - p.cost - p.hedge_cost + 1e-9:
                record(s.ts, s.market, "exposure_limit_rejected", hedge=hedge)
                return 0
            if value + charge > available + 1e-9:
                record(s.ts, s.market, "cash_limit_rejected", hedge=hedge)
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

        while events:
            ts, kind, _, item = heappop(events)
            if kind == 2:
                p = positions.get(item)
                if p and p.state in ("MERGE_PENDING", "MERGE_EXIT_PENDING") and p.due == ts:
                    finish(p, ts, p.hedged, "pair" if p.state == "MERGE_PENDING" else "risk_exit")
                continue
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
                finish(p, ts, payout, "risk_exit" if p.state == "MERGE_EXIT_PENDING" else
                       "pair" if p.hedged >= p.qty-1e-8 else "settlement")
                continue
            s = item
            liquidity.observe(s.market, "UP", s.up)
            liquidity.observe(s.market, "DOWN", s.down)
            h = history[s.market]
            h.append(s)
            p = positions.get(s.market)
            if p and p.state in ("MERGE_PENDING", "MERGE_EXIT_PENDING"):
                continue
            if p:
                if p.state in ("FIRST_ORDER_PENDING", "HEDGE_ORDER_PENDING", "EXIT_PENDING") and ts-p.due > c.max_age:
                    if p.state == "FIRST_ORDER_PENDING":
                        record(ts, s.market, "entry_expired")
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
                        complete_pair(p, ts, p.qty, "pair")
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
                        complete_pair(p, ts, p.hedged, "risk_exit")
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
                                    complete_pair(p, ts, p.qty, "pair")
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
            if (s.market in seen or s.end-ts < c.min_remaining or len(positions) >= c.max_positions
                    or risk.initial <= 0 or risk.exposure <= 0 or daily[day] <= -risk.daily_loss):
                if audit and s.market not in seen and s.end-ts >= c.min_remaining and any(
                    s.book(k).asks and s.book(k).asks[0].price <= c.entry for k in ("UP", "DOWN")):
                    reason = ("position_limit" if len(positions) >= c.max_positions else
                              "daily_loss" if daily[day] <= -risk.daily_loss else "zero_risk_budget")
                    blocked(ts, s.market, reason)
                if audit and not execution_audit:
                    record(ts, s.market, "risk_or_time_blocked")
                continue
            candidates = [(s.book(side).asks[0].price, side) for side in ("UP", "DOWN")
                          if s.book(side).asks and s.book(side).asks[0].price <= c.entry]
            if not candidates:
                continue
            price, side = min(candidates)
            if c.entry_filter == "ev":
                from .ev_gate import allows
                if not allows(ev_stats, s.coin, ts, c.ev_half_life, c.ev_min_samples,
                              c.ev_prior, c.ev_z):
                    record(ts, s.market, "ev_gate_blocked")
                    continue
            wins, total = prior[s.coin]
            if score(h, side, (wins+1)/(total+2))[0] < c.min_score:
                continue
            if self.entry_policy is not None:
                from .predictor import features
                from .prearmed_entry_calibration import predict
                values = features(h, side, c)
                probability = predict(self.entry_policy["model"], {"features": values})
                if probability < self.entry_policy["threshold"]:
                    seen.add(s.market)
                    record(ts, s.market, "calibration_gate_blocked", probability=probability)
                    continue
            if self.payoff_policy is not None:
                from .predictor import features
                from .payoff_gate_study import predict, selected
                estimate = predict(self.payoff_policy["model"], {"coin": s.coin, "features": features(h, side, c)})
                if not selected(None, estimate, self.payoff_policy["threshold"]):
                    seen.add(s.market)
                    record(ts, s.market, "payoff_gate_blocked", estimate=estimate)
                    continue
            if self.predictor is not None:
                from .predictor import features, policy_probability
                probability = policy_probability(self.predictor, features(h, side, c))
                if probability < self.predictor["threshold"]:
                    # The research model evaluates the first eligible signal per market.
                    seen.add(s.market)
                    continue
            if self.sequence is not None:
                from .sequential_research import decision
                probability = decision(h, side, self.sequence, c, cross)
                if probability is None:
                    continue
                record(ts, s.market, "sequential_shadow_score", probability=probability)
                if probability < self.sequence["threshold"]:
                    continue
            unit = price + fee(1, price, s.fee_rate)
            allocation = 1.0
            if c.allocation_mode == "adaptive":
                from .allocation import allocation_scale
                allocation = allocation_scale(allocation_stats, s.coin, c.allocation_strength,
                                              c.allocation_gain, c.allocation_min, 1.0)
            entry_budget = risk.initial*allocation
            max_target = (c.pair_target if self.size_to_initial_target else
                          scheduled_target(c.pair_target, c.max_wait) if self.relax else c.pair_target)
            entry_qty = entry_budget/unit
            exposure_qty = risk.exposure/(max_target+s.fee_rate/2)
            qty = min(entry_qty, exposure_qty)
            qty = floor(qty*100 + 1e-9)/100
            if qty < max(s.minimum(side), s.minimum(opposite(side))):
                minimum = max(s.minimum(side), s.minimum(opposite(side)))
                reason = ("minimum_exceeds_exposure" if exposure_qty < minimum and entry_qty >= minimum else
                          "minimum_exceeds_entry_budget" if entry_qty < minimum and exposure_qty >= minimum else
                          "minimum_exceeds_both_budgets" if entry_qty < minimum and exposure_qty < minimum else
                          "minimum_after_rounding")
                blocked(ts, s.market, reason)
                if audit and not execution_audit:
                    record(ts, s.market, "below_minimum_size", quantity=qty)
                continue
            budget = qty*unit
            # Reserve the worst-case complementary purchase including a fee buffer.
            reserve = qty * (1-price + s.fee_rate/4)
            committed = sum(x.reserved for x in positions.values())
            if cash-risk.reserve-committed < budget+reserve:
                blocked(ts, s.market, "cash_reservation")
                if audit and not execution_audit:
                    record(ts, s.market, "reserve_blocked")
                continue
            p = Position(s.market, s.coin, side, s.end, due=ts+c.latency,
                         requested=qty, limit=price, reserved=reserve+budget, exposure_limit=risk.exposure,
                         entry_equity=equity_value(), entry_budget=entry_budget, risk_scale=scale*allocation)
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
                if self.sequence is not None or self.entry_policy is not None or self.payoff_policy is not None:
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
            if research_id is not None:
                result["checkpoint"]["research_id"] = research_id
            if self.sequence is not None:
                result["checkpoint"]["sequence_id"] = sequence_id
                result["checkpoint"]["sequence_reference"] = [
                    r for r in sequence_reference if as_of-75 <= r[1] <= as_of]
        return result



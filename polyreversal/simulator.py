from dataclasses import dataclass, field, asdict
from collections import defaultdict
from datetime import datetime, timezone
from math import isfinite
from .models import fee, opposite
from .features import score
from .sizing import limits
from .controller import drawdown_scale


@dataclass(frozen=True)
class Config:
    balance: float = 25
    entry: float = .20
    pair_target: float = .80
    min_remaining: float = 300
    initial_budget: float = 2
    max_exposure: float = 5
    max_positions: int = 2
    daily_loss: float = 2
    reserve: float = 10
    latency: float = 1
    max_wait: float = 300
    exit_policy: str = "hold"
    stop_bid: float = .05
    max_pair_loss: float = .05
    min_score: float = 0
    max_age: float = 15
    settlement_delay: float = 60
    sizing_mode: str = "equity"
    initial_fraction: float = .08
    exposure_fraction: float = .20
    reserve_fraction: float = .40
    daily_loss_fraction: float = .08
    controller: str = "none"
    controller_drawdown: float = .20
    controller_min_scale: float = .25

    def __post_init__(self):
        if not (all(isfinite(v) for v in vars(self).values() if isinstance(v, (int, float))) and
                0 < self.entry < self.pair_target < 1 and self.balance > 0 and
                self.initial_budget > 0 and self.max_exposure >= self.initial_budget and
                self.max_positions > 0 and self.daily_loss > 0 and self.reserve >= 0 and
                self.latency >= 0 and self.max_wait > 0 and self.min_remaining >= 0 and
                self.exit_policy in ("hold", "sell", "hedge") and 0 <= self.min_score <= 1 and
                self.max_age > 0 and self.settlement_delay >= 0 and 0 <= self.stop_bid < 1 and 0 <= self.max_pair_loss < 1 and
                self.sizing_mode in ("equity", "fixed") and
                all(isfinite(x) and 0 < x <= 1 for x in (self.initial_fraction, self.exposure_fraction,
                    self.reserve_fraction, self.daily_loss_fraction, self.controller_drawdown,
                    self.controller_min_scale)) and self.initial_fraction <= self.exposure_fraction and
                self.controller in ("none", "drawdown")):
            raise ValueError("Invalid strategy configuration")


@dataclass
class Position:
    market: str
    coin: str
    side: str
    end: float
    state: str = "FIRST_ORDER_PENDING"
    due: float = 0
    requested: float = 0
    limit: float = 0
    reserved: float = 0
    qty: float = 0
    original_qty: float = 0
    exposure_limit: float = 0
    entry_equity: float = 0
    entry_budget: float = 0
    risk_scale: float = 1
    cost: float = 0
    hedged: float = 0
    hedge_cost: float = 0
    proceeds: float = 0
    opened: float = 0
    timeline: list = field(default_factory=list)

    def transition(self, state, ts):
        self.state = state
        self.timeline.append({"ts": ts, "state": state})


class Simulator:
    """Snapshot replay. Orders execute only on a later eligible observation."""
    def __init__(self, config=Config()):
        self.c = config

    def run(self, snapshots, outcomes, as_of=None, resolution_times=None):
        c = self.c
        cash = c.balance
        positions, seen, history, trades, equity = {}, set(), defaultdict(list), [], []
        daily = defaultdict(float)
        day_open = {}
        peak_equity = c.balance
        scale = 1.0
        prior = defaultdict(lambda: [0, 0])

        def equity_value():
            # Keep unsold shares at acquisition cost and account for partial exits.
            return max(0, cash + sum(p.cost * p.qty / p.original_qty + p.hedge_cost
                       for p in positions.values() if p.original_qty > 0))
        # Settlement is processed at expiry, after all pre-expiry snapshots.
        events = [(s.ts, 1, i, s) for i, s in enumerate(snapshots)]
        ends = {s.market: s.end for s in snapshots}
        resolution_times = resolution_times or {}
        events += [(max(end+c.settlement_delay, resolution_times.get(market, 0)), 0, i, market)
                   for i, (market, end) in enumerate(ends.items())]
        events.sort(key=lambda e: e[:3])
        if as_of is not None:
            events = [e for e in events if e[0] <= as_of and (e[1] != 0 or e[3] in outcomes)]

        def finish(p, ts, payout, reason):
            nonlocal cash
            cash += payout
            pnl = p.proceeds + payout - p.cost - p.hedge_cost
            daily[datetime.fromtimestamp(ts, timezone.utc).date().isoformat()] += pnl
            p.transition("COMPLETED", ts)
            trades.append({"market": p.market, "coin": p.coin, "side": p.side,
                           "pnl": pnl, "reason": reason, "completed_pair": p.hedged >= p.qty-1e-8,
                           "entry_equity": p.entry_equity, "initial_budget_limit": p.entry_budget,
                           "exposure_limit": p.exposure_limit, "first_leg_cost": p.cost, "risk_scale": p.risk_scale,
                           "timeline": p.timeline})
            prior[p.coin][0] += int(p.hedged >= p.qty-1e-8)
            prior[p.coin][1] += 1
            positions.pop(p.market, None)
            equity.append((ts, equity_value()))

        def buy(p, s, hedge=False, limit=None):
            nonlocal cash
            side = opposite(p.side) if hedge else p.side
            wanted = p.qty-p.hedged if hedge else p.requested
            q, value = s.book(side).fill(wanted, limit if limit is not None else p.limit)
            charge = fee(q, value, s.fee_rate)
            # Do not spend cash reserved for other positions or the minimum reserve.
            day = datetime.fromtimestamp(s.ts, timezone.utc).date().isoformat()
            risk = limits(c, equity_value(), day_open[day])
            available = cash - risk.reserve - sum(x.reserved for x in positions.values() if x is not p)
            if hedge and value + charge > p.exposure_limit - p.cost - p.hedge_cost + 1e-9:
                return 0
            if value + charge > available + 1e-9:
                return 0
            cash -= value + charge
            if hedge:
                p.hedged += q
                p.hedge_cost += value + charge
                p.reserved = max(0, p.reserved - value - charge)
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
            h = history[s.market]
            h.append(s)
            p = positions.get(s.market)
            if p:
                if p.state in ("FIRST_ORDER_PENDING", "HEDGE_ORDER_PENDING", "EXIT_PENDING") and ts-p.due > c.max_age:
                    if p.state == "FIRST_ORDER_PENDING":
                        positions.pop(s.market)
                        continue
                    p.transition("WAITING_FOR_REVERSAL", ts)
                if p.state == "FIRST_ORDER_PENDING" and ts >= p.due:
                    q = buy(p, s)
                    if q <= 0:
                        positions.pop(s.market)
                        continue
                    p.opened = ts
                    p.transition("WAITING_FOR_REVERSAL", ts)
                elif p.state == "HEDGE_ORDER_PENDING" and ts >= p.due:
                    buy(p, s, True, p.limit)
                    p.transition("WAITING_FOR_REVERSAL", ts)
                    if p.qty-p.hedged <= 1e-8:
                        finish(p, ts, p.qty, "pair")
                        continue
                elif p.state == "EXIT_PENDING" and ts >= p.due:
                    q, value = s.book(p.side).fill(p.qty-p.hedged, 0, buy=False)
                    if q:
                        cash += value-fee(q, value, s.fee_rate)
                        p.proceeds += value-fee(q, value, s.fee_rate)
                        p.qty -= q
                    if p.qty-p.hedged <= 1e-8:
                        finish(p, ts, p.hedged, "risk_exit")
                        continue
                    p.transition("WAITING_FOR_REVERSAL", ts)
                if p.state == "WAITING_FOR_REVERSAL":
                    target = c.pair_target - p.cost/p.qty
                    opp = s.book(opposite(p.side))
                    if opp.asks and opp.asks[0].price <= target and target > 0:
                        p.limit = target
                        p.due = ts+c.latency
                        p.transition("HEDGE_ORDER_PENDING", ts)
                    elif (ts-p.opened >= c.max_wait or s.end-ts <= max(c.latency*2, 2)
                          or (s.book(p.side).bids and s.book(p.side).bids[0].price <= c.stop_bid)):
                        if c.exit_policy == "sell":
                            p.due = ts+c.latency
                            p.transition("EXIT_PENDING", ts)
                        elif c.exit_policy == "hedge" and opp.asks:
                            p.limit = min(1, 1+c.max_pair_loss-p.cost/p.qty-s.fee_rate/4)
                            if p.limit <= 0:
                                continue
                            p.due = ts+c.latency
                            p.transition("HEDGE_ORDER_PENDING", ts)
                continue
            risk = limits(c, equity_value(), day_open[day], scale)
            if (s.market in seen or s.end-ts < c.min_remaining or len(positions) >= c.max_positions
                    or risk.initial <= 0 or risk.exposure <= 0 or daily[day] <= -risk.daily_loss):
                continue
            candidates = [(s.book(side).asks[0].price, side) for side in ("UP", "DOWN")
                          if s.book(side).asks and s.book(side).asks[0].price <= c.entry]
            if not candidates:
                continue
            price, side = min(candidates)
            wins, total = prior[s.coin]
            if score(h, side, (wins+1)/(total+2))[0] < c.min_score:
                continue
            unit = price + fee(1, price, s.fee_rate)
            qty = min(risk.initial/unit, risk.exposure/(c.pair_target+s.fee_rate/2))
            budget = qty*unit
            # Reserve the worst-case complementary purchase including a fee buffer.
            reserve = qty * (1-price + s.fee_rate/4)
            committed = sum(x.reserved for x in positions.values())
            if cash-risk.reserve-committed < budget+reserve:
                continue
            p = Position(s.market, s.coin, side, s.end, due=ts+c.latency,
                         requested=qty, limit=price, reserved=reserve+budget, exposure_limit=risk.exposure,
                         entry_equity=equity_value(), entry_budget=risk.initial, risk_scale=scale)
            p.transition("FIRST_ORDER_PENDING", ts)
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
        result["current_limits"] = vars(limits(c, equity_value(), day_open.get(day, equity_value()), scale)) if events else vars(limits(c, equity_value(), equity_value(), scale))
        result["open_positions"] = [asdict(p) for p in positions.values()]
        return result


def report(trades, equity, starting, cash, daily):
    pnls = [t["pnl"] for t in trades]
    gross_win = sum(max(0, x) for x in pnls)
    gross_loss = -sum(min(0, x) for x in pnls)
    peak = starting
    drawdown = 0
    for _, value in equity:
        peak = max(peak, value)
        drawdown = max(drawdown, peak-value)
    streak = longest = 0
    for x in pnls:
        streak = streak+1 if x < 0 else 0
        longest = max(longest, streak)
    coins = defaultdict(float)
    for t in trades:
        coins[t["coin"]] += t["pnl"]
    return {"starting": starting, "ending": cash, "net_profit": cash-starting,
            "trades": len(trades), "hedge_completion_rate": sum(t["completed_pair"] for t in trades)/len(trades) if trades else 0,
            "average_success": sum(t["pnl"] for t in trades if t["completed_pair"])/sum(t["completed_pair"] for t in trades) if any(t["completed_pair"] for t in trades) else 0,
            "average_failed": sum(t["pnl"] for t in trades if not t["completed_pair"])/sum(not t["completed_pair"] for t in trades) if any(not t["completed_pair"] for t in trades) else 0,
            "max_drawdown_settled": drawdown, "profit_factor": gross_win/gross_loss if gross_loss else None,
            "average_active_day_profit": sum(daily.values())/len(daily) if daily else 0,
            "longest_losing_streak": longest, "profit_by_coin": dict(coins),
            "daily": dict(daily), "equity": equity, "trade_details": trades}

"""Render historical result summaries without rerunning simulations."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def money(x):
    return "—" if x is None else f"{x:.4f}"


def render(path):
    r = json.loads(Path(path).read_text(encoding="utf-8"))
    lines = ["# Historical portfolio results", "", f"Source report: `{path}`", "",
             f"Market interval range {utc(r['start'])} to {utc(r['end'])}.",
             f"{r['observed_markets']} observed markets, {r['eligible_quote_markets']} first-quote eligible markets, "
             f"{r['counts'].get('snapshots', 0)} snapshots and {r['observed_utc_days']} observed UTC dates.",
             "", "Daily metrics include elapsed calendar gaps and delayed settlement dates. "
             "Observed dates can be partial. All portfolios start at $25 and compound without resets.",
             "", "| Policy | Ending | Net | Daily mean | Trades | Days + / − / 0 trades | Drawdown | Worst day | Hedge | PF | Fees | Daily mean 95% block interval |",
             "|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|"]
    for name, m in r["portfolios"].items():
        ci = m["daily_mean_bootstrap_95"]
        ci_text = f"{money(ci['lower_95'])} to {money(ci['upper_95'])}" if ci else "—"
        hedge = "—" if m["hedge_completion_rate"] is None else f"{m['hedge_completion_rate']:.1%}"
        lines.append(f"| {name} | {money(m['ending_cost_basis_equity'])} | {money(m['realized_net_pnl'])} | "
            f"{money(m['average_daily_realized_pnl'])} | {m['closed_trades']} | "
            f"{m['profitable_days']} / {m['losing_days']} / {m['zero_trade_days']} | "
            f"{money(m['max_cost_basis_drawdown'])} | {money(m['worst_day'])} | {hedge} | "
            f"{money(m['profit_factor'])} | {money(m['closed_trade_fees'])} | {ci_text} |")
    lines += ["", "## Signal and trade economics", "",
              "Quote-eligible markets include skipped entries. Net per quote is descriptive.",
              "", "| Policy | Net per eligible quote | Mean winning trade | Mean losing trade |",
              "|---|---:|---:|---:|"]
    for name, m in r["portfolios"].items():
        wins = sum(c["wins"] for c in m["by_coin"].values())
        losses = sum(c["losses"] for c in m["by_coin"].values())
        pf, net = m["profit_factor"], m["realized_net_pnl"]
        if pf is None:
            gross_loss, gross_win = 0, net
        elif abs(pf-1) > 1e-9:
            gross_loss = net/(pf-1)
            gross_win = gross_loss*pf
        else:
            gross_loss = gross_win = None
        per_signal = net/r["eligible_quote_markets"] if r["eligible_quote_markets"] else None
        win_mean = gross_win/wins if wins and gross_win is not None else None
        loss_mean = -gross_loss/losses if losses and gross_loss is not None else None
        lines.append(f"| {name} | {money(per_signal)} | {money(win_mean)} | {money(loss_mean)} |")
    lines += ["", "## Coin attribution", "", "| Policy | Coin | Trades | Wins | Losses | Net | Fees |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for name, m in r["portfolios"].items():
        for coin, c in sorted(m["by_coin"].items()):
            lines.append(f"| {name} | {coin} | {c['trades']} | {c['wins']} | {c['losses']} | "
                         f"{money(c['pnl'])} | {money(c['fees'])} |")
    lines += ["", "## Chronological daily slices", "",
              "These fixed-policy slices use the same continuous portfolio. They are descriptive "
              "and are not independently trained holdouts.", "",
              "| Policy | UTC dates | Net | Closed |", "|---|---|---:|---:|"]
    for name, m in r["portfolios"].items():
        days = sorted(m["daily"])
        n = len(days)
        for block in (days[:max(1, int(n*.6))], days[max(1, int(n*.6)):max(2, int(n*.8))],
                      days[max(2, int(n*.8)):]):
            if block:
                lines.append(f"| {name} | {block[0]} to {block[-1]} | "
                             f"{money(sum(m['daily'][d]['pnl'] for d in block))} | "
                             f"{sum(m['daily'][d]['trades'] for d in block)} |")
    lines += ["", "Cost-basis drawdown excludes liquidation marks. Fees cover closed trades. "
              "Profit factor is undefined when there are no losses. Bootstrap intervals are "
              "descriptive and unreliable with few days and correlated markets. "
              "Payoff results before the artifact cutoff are retrospective.",
              "", "Historical evidence cannot establish live fills or support $2/day. "
              "See the research checkpoint for data provenance and assumptions."]
    return "\n".join(lines)+"\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("report")
    p.add_argument("--output", default="docs/historical-validation-report.md")
    a = p.parse_args()
    Path(a.output).write_text(render(a.report), encoding="utf-8")

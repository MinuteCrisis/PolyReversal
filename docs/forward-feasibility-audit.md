# Phase 2.1 forward evaluation feasibility audit

## Findings

The $25 paper portfolios remain unchanged. They can submit a minimum-sized order at inception under current metadata, but the configuration is fragile. A single ordinary loss can leave the frozen sizing controller unable to meet the minimum on subsequent entries. With no open positions, new funding, changed constraints or other source of equity growth, that state can persist indefinitely. The monitor continues independent research evaluations without resetting either portfolio.

At a $25 peak, five shares require at least $24.874475 equity at zero fee, $24.895469 at a 1% fee rate and $24.979152 at a 5% fee rate under the frozen controller. These thresholds assume no positions, the configured entry cap and target, and the current peak. The simpler $24.875 exposure-only calculation omits the controller and uses a slightly different fee assumption. A loss on a roughly $1 entry can exceed all these buffers. The controller reduces risk as equity falls. Cash reservations, position limits and daily loss limits can block orders sooner.

The exchange supplies the minimum share size and fee schedule. The collector obtains `min_order_size` from CLOB book metadata. Active local metadata at the snapshot showed five shares on both sides and fee rates of 0.01 or 0.05. The 20% gross exposure limit, entry budget, reserve and drawdown scaling are internal controls. See [Polymarket order documentation](https://docs.polymarket.com/trading/place-orders) and [market details](https://docs.polymarket.com/market-data/market-details). An independent direct request to the public CLOB endpoint returned HTTP 403 during the audit. Local collector metadata and official documentation were used for verification. Network resets have also appeared in the collector log.

## Live snapshot

At 2026-12-21 04:22:50 UTC the monitor reported the following. Values change each minute. The sizing is a cost-basis projection at the worker checkpoint, and the maximum shown is before the position and reservation checks.

| Metric | Baseline | Payoff |
|---|---:|---:|
| Starting balance | $25 | $25 |
| Current balance | $25 | $25 |
| Available after reserve | $4.7344 | $15 |
| Minimum order | 5 shares | 5 shares |
| Maximum sizing by market | 5.02–5.12 shares | 5.02–5.12 shares |
| Signals received | 8 | 8 |
| Policy accepted | 8 | 2 |
| Order requested | 6 | 2 |
| No order requested | 2 | 6 |
| Signals with entry fills | 2 | 0 |
| Completed trades | 0 | 0 |
| Realized paper P&L | $0 | $0 |
| Eligibility | Blocked, position limit | Eligible subject to signal and policy |

Accepted signals in the dashboard mean order requests. Policy acceptance and actual fills are separately recorded. Position-limit blockage is temporary if positions resolve. The current snapshot does not show a capital lockout. The report contains per-market sizing, exact reasons, reserves and minimum-equity thresholds.

At that snapshot the latest market book was 1.75 seconds old, the collector heartbeat 16.93 seconds old and the forward update estimate 5.57 seconds old. The last hour had 28 internal per-market gaps longer than 15 seconds, with a maximum of 31.85 seconds. The worker timestamp is estimated from its persisted watermark plus the ten-second processing delay. The health command also reads the live source database directly.

## Independent signal research

`polyreversal.feasibility_monitor` reads the existing source and forward journal without modifying them. It writes its own `data/signal-feasibility-v6.sqlite` and `reports/feasibility-status.json`. Each eligible first signal is evaluated with fresh hypothetical $25 capital, using the frozen baseline and payoff rules. It records execution events, fills, partial or failed hedges, fees, worst-case loss and the original portfolio's observed order and fill status. It uses only information available at the decision for policy selection. A second execution scenario adds three seconds of latency, halves visible depth and adds one cent of slippage. A missing stretch of data censors the result and preserves the observed prefix. Pending signals await sufficient recorded data. The original portfolio's ability to execute is unknown when the journal supplies no decisive evidence.

Independent results cannot be compounded or presented as achievable portfolio returns. The live snapshot had 2 evaluated, 1 censored and 5 pending signals. The two evaluated signals produced no completed trades. This is insufficient evidence of profitability. The original journal and all original risk controls remain in place.

## Historical capital sensitivity

The same frozen rules and percentage risk controls were replayed on the existing historical order books. Only starting capital changed. The independent audited replay matched the frozen simulator for all four balances. Full results are in [the JSON report](phase2-1-capital-sensitivity.json).

| Start | Filled / completed | Minimum rejected | Risk rejected | Net return | Max settled drawdown | Structural lockout |
|---:|---:|---:|---:|---:|---:|---:|
| $25 | 18 / 18 | 6 | 173 | 30.67% | $3.63 | 6/210, 2.86% |
| $50 | 20 / 20 | 0 | 177 | 24.32% | $9.95 | 0/210 |
| $100 | 20 / 20 | 0 | 177 | 24.00% | $19.79 | 0/210 |
| $250 | 15 / 15 | 0 | 191 | 2.45% | $30.77 | 0/210 |

Rejection categories can overlap. Structural lockout counts first eligible markets for which the equity/controller sizing bound is below the market minimum, excluding position reservations. Drawdown is an absolute settled-equity decline. These are exploratory results on a reused archive and do not establish future returns. No starting balance was changed.

## Operations

The dashboard at [http://127.0.0.1:8767](http://127.0.0.1:8767) shows the monitor, portfolio status, blocking reasons, signal counts, independent results and data gaps. The already-running supervisor uses its previously loaded code. Its original dashboard on port 8766 remains available. The monitor and updated dashboard currently run separately and are not yet watched by the old supervisor. Check the health command if either stops. The updated supervisor includes both on its next normal startup.

From the project directory run `.\scripts\check-feasibility.ps1`. The command checks worker processes, monitor freshness, the live collector heartbeat and market data, and the dashboard API. Exit code 1 indicates a failed check. The monitor checks every 60 seconds. Network interruptions can make a previously healthy check stale.

The Python processes run independently of the Codex interface. Closing Codex should leave the supervisor and workers running while Windows remains on. An OS reboot stops them. There is no automatic application startup task configured. The supervisor starts the workers and resumes their persisted state; actual Windows reboot and Codex-close tests were not performed. The isolated lifecycle test completed two supervisor cycles against the same temporary database, with HTTP 200 and clean shutdowns. Snapshot counts increased from 98 to 196 after restart. One PTB observer startup warning occurred in the first cycle. The forward journal resume test also verified that repeating an update does not duplicate events. The isolated lifecycle test did not exercise an OS reboot or the live forward journal. Before starting the updated supervisor, gracefully stop the old supervisor and separately launched workers/dashboard to avoid competing locks. Then run `.\.runtime\python.exe -B -m polyreversal.supervisor --db data/predictor-live.sqlite --port 8766 --sequence data/frozen-sequence-v1.json --reference binance --logs reports/supervisor` from the project directory. The updated dashboard will then be on port 8766 and the monitor will be managed by the supervisor. Preserve the database and journal files.

## Answers for tomorrow

- Both portfolios will continue evaluating signals while their worker and data feed remain healthy. Seven days of uninterrupted data is not guaranteed.
- Either portfolio can become permanently unable to enter under frozen risk rules after a sufficiently large loss. Temporary position limits can also block entries.
- $25 is sufficient for initial minimum-sized orders under observed metadata, with very little loss tolerance. It is operationally fragile.
- Independent signal research can continue after a portfolio locks out. Its hypothetical sums are not portfolio returns.
- Check the health command, latest book and worker ages, data gaps, blocked reasons, completed trades and actual paper P&L. Review censored and pending signals separately.

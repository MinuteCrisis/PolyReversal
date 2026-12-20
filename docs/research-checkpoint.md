# Research checkpoint

## Parameter search

The original 192 valid entry, pair-cost and time-remaining combinations
were evaluated using the recorded-book archive and the live capture.
Neither search selected a policy under the validation criteria.
The archive baseline earned $8.74 on five validation trades and lost
$4.34 on four final-block trades from a $25 starting portfolio.
These simulated results use sparse top-of-book observations and assumed
historical fees. They cannot establish executable returns.

```powershell
python -m polyreversal.plan_grid --db data/historical-gensx.sqlite --output reports/plan-grid-archive.json --workers 4
python -m polyreversal.plan_grid --db data/predictor-live.sqlite --output reports/plan-grid-forward.json --workers 8
```

## Forward selection and execution stress

The archive walk-forward experiment with a 192-interval lookback and
192-interval folds ended at $20.30 for policy selection and $24.41 for
the fixed baseline. Each started at $25. The archive uses a 24-hour
label delay, so boundary exclusions remove many intervals. Shorter folds
can produce no trades at all. Treat the result as exploratory.

```powershell
python -m polyreversal.walkforward --db data/historical-gensx.sqlite --output reports/walkforward-archive-24h-lag.json --lookback 192 --fold 192
python -m polyreversal.stress --db data/predictor-live.sqlite --hours 2 --output reports/stress-recent.json
```

One two-hour live-data replay lost $2.26 under the baseline fill model.
Delay and reduced-depth scenarios also lost money. The sample contained
only two baseline closed trades, so the estimates are highly uncertain.
Continue collecting fresh observations and preserve future holdouts
before promoting any policy.

## Forward validation

The `drawdown_control` policy was frozen on 20 December 2026 for
the fixed UTC window 21 December 2026 through 20 January 2027.
The manifest is `data/forward-drawdown-v3.json`. Earlier manifests
are superseded. Version 3 replays the fixed future window from a fresh
$25 for each policy and checks the paper-run identity.

```powershell
python -m polyreversal.forward_gate --db data/predictor-live.sqlite evaluate --manifest data/forward-drawdown-v3.json
```

The gate checks the running build and policy, paper-run identity,
daily book coverage, settled results and approximate moving-block
bootstrap intervals. It compares the candidate with the baseline.
The research thresholds require at least 80% coverage per asset and
90% average coverage on each day, using a six-second observation hold.
The candidate's mean daily P&L and its improvement over baseline must
both have positive lower bootstrap bounds. These thresholds are
conservative research choices and can be sensitive to missing listings.
Trades are attributed to entry day after settlement. The $2 daily
target is reported separately. A passing statistical gate still
requires operational and operator-eligibility review. No live orders
are enabled by this tool. The 10-minute P&L report includes validation
progress. Run the full evaluation separately after the window ends.
It can take tens of minutes on a month of data.

## Correctness and reversal-edge audit, 20 December 2026

**Conclusion C — insufficient independent evidence.** The sequential strategy
has not demonstrated positive out-of-sample net expectancy or the
aspirational $2 daily return. Keep the baseline and payoff gate frozen,
and continue the existing paper collectors while fresh observations accumulate.
No live orders, wallet connections or remote pushes were made.

### Verified and changed

The regression suite passed 401 tests with zero failures or skips. SQLite
quick checks passed for seven databases. Saved shadow checkpoints reconciled,
and an independent raw-book baseline replay matched the saved four closed
trades and $25.96074248 ending cash. This is a separate historical checkpoint.
The active collector and shadow were preserved. Only the read-only audit
worker was restarted to load the updated diagnostics.

The graph audit records signal and simulated fill prices separately,
reconstructs candidates from raw books, checks distinct token identities,
chronology, depth and nonnegative per-share cost invariants, and separates
historical shape, quoted, depth, latency, static rule and portfolio stages.
The isolated replay includes execution events, entry failure details and
hedge diagnostics. Portfolio permission requires ledger evidence. Generic
simulator risk blocks and failures lacking sufficient evidence remain
unresolved rather than being assigned a fabricated cause.

The earlier BNB and HYPE reports used signal asks of $0.08 and $0.21 and
reported combined costs of $0.0505 and $0.2087. The overwritten report
does not preserve enough identity to reproduce those exact historical
numbers. Raw-book reconstruction of corresponding improved-ask examples
found BNB $0.04 + $0.001 and HYPE $0.20 + $0.001 before fees.
With the recorded 1% crypto fee formula, these total $0.04139399 and
$0.20260999 per matched share. These are hypothetical arrival-book fills
at different timestamps from the signals. They are not actual orders,
and cannot establish queue priority. Both examples were late for the
baseline's minimum remaining-time rule. One checkpoint reconciled
21 of 21 candidates, and a later audit reconciled 26 of 26.

The audit separates cash, reservations, realized net, fees and
liquidation marks. Bid-depth liquidation uses recorded books and taker fees.
Missing or stale books and insufficient bid depth make drawdown incomplete;
the observed drawdown can understate the true maximum. The frozen baseline
does not enforce a worst-case daily $2 loss guarantee. A recorded entry
could expose approximately $2.99 of daily losses including outstanding
first legs and realized losses. The separate budget simulator is not the
frozen baseline.

### Measured results

At the 14:08 UTC forward watermark, both policies started at $25.
The baseline had two closed trades, one pair and one loss. Realized net
P&L was -$0.65163621, cash $24.34836379 and no open positions. Its largest
loss was $0.99408741. The payoff gate had one closed pair at +$0.59556864
and one open position. Cash was $25.05843864, with $4.66712 reserved.
The open position's recorded liquidation P&L was approximately -$0.52.
Cost-basis equity was $25.59556864 and liquidation equity approximately
$25.08. These simulated results change with the forward watermark.
The 28 observed markets produced 23 first signals. Isolated requests and
fills exclude portfolio competition. Favorable historical graphs are
hindsight observations.

Earlier walk-forward totals across four independent $25 folds were
-$3.96 baseline and +$1.07 gate, with 17 and 2 closed trades respectively.
Under conservative execution they were -$5.00 and +$0.60, with 11 and
1 trades. These are sums of independent blocks, not continuous portfolio
returns. The single holdout study also had very few trades. No policy
has met the 30-day and 100-closed-position research checkpoints.

### Review and decisions

DeepSeek DeepThink was enabled for a sanitized independent review.
It supported the cost arithmetic and highlighted queue uncertainty,
look-ahead, unmatched exposure and small samples. We accepted the
recommendations to separate opportunity stages, value open exposure,
pre-register comparisons and assess time blocks. We rejected the claim
that a marketable order cannot receive a better arrival ask. Recorded
books can improve between signal and execution. The review cannot verify
real fills or prove an edge. No private source or credentials were shared.

The frozen reference is PrearmedHedgeSimulator, with the frozen payoff
gate as the sole primary challenger. No new strategy was promoted.
Prior retry and price-buffer experiments were not repeated. Historical
archives and the recorded feed differ in coverage, asset mix, sampling
and fee assumptions. Binance spot alignment with the settlement oracle
remains unverified. Local receipt timestamps do not establish exchange
ordering or queue priority. Tick enforcement and venue-specific rounding
need further execution validation. The frozen simulator's generic risk
rejection does not identify every portfolio cause.

Official references include [fees](https://docs.polymarket.com/trading/fees),
[order books](https://docs.polymarket.com/concepts/prices-orderbook),
[market stream](https://docs.polymarket.com/api-reference/wss/market) and
[orders](https://docs.polymarket.com/trading/place-orders).

### Resume validation

Run from the repository root in PowerShell. The audit reads existing
shadow state and writes a local report. Do not start another collector
or shadow while the existing workers are active.

~~~powershell
.\.runtime\python.exe -B -m unittest discover -s tests
.\.runtime\python.exe -B -m polyreversal.payoff_forward_audit --output reports/payoff-review.json
.\.runtime\python.exe -B -m polyreversal.reversal_graph_audit --reconcile-report reports/payoff-review.json --output reports/graph-review.json
.\.runtime\python.exe -B -m polyreversal.daily_risk_audit --model baseline
~~~

For the existing exploratory walk-forward study only, the fixed cutoff is
`python -m polyreversal.payoff_walkforward --hours 24 --as-of 1797771986.164605 --output reports/payoff-walkforward.json`.
Do not count a replay as fresh evidence. When independent chronological
data accumulate, evaluate the frozen policies on the same future window
with conservative execution, time-block uncertainty and portfolio
drawdown. Use at least 30 distinct days and 100 closed first-leg positions
per policy before strong claims. If those checkpoints remain unmet, retain
conclusion C and avoid further parameter searches.

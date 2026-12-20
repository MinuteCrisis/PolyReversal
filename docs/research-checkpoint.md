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

## Independent engineering and research audit

The frozen prearmed and payoff policies remain unchanged. All new risk logic is
in ExperimentalPrearmedRisk and is intended for isolated research replay.
Historical files live under data/research-public and are never fed into the
frozen validation workers. No real orders or paid data were used.

### Health and risk

The supervisor, collector, paper bot and shadow workers were running at audit
time. Snapshot counts and heartbeats advanced, SQLite quick checks passed,
and frozen build signatures matched. The PTB observer remains blocked by an
HTTP 403 and is not receiving new observations. The sequence monitor had
failed on incomplete books. Its diagnostic-only path now excludes and names
those markets, and produced a fresh diagnostic report after restart. This
report cannot substitute for a complete frozen evaluation.

The experimental replay budgets realized daily losses plus the worst-case
loss of pending and open positions, including matched payouts and proceeds.
It permits risk-reducing hedges when already over budget. Tests cover pending
orders, partial hedges, realized gains and losses, and resumed state.
The old frozen baseline can exceed its nominal daily loss cap. The new bound
depends on the simulator's execution and settlement assumptions.

Across early, middle and late historical blocks, baseline base P&L was
+$9.51, +$3.90 and -$1.46. Experimental base P&L was +$8.27, +$3.90
and -$1.46. Conservative results were baseline +$3.45, -$2.09, -$1.52
and experimental -$0.32, -$1.73, -$1.52. Each block starts at $25.
These are independent replay blocks, with assumed fees and execution,
and do not establish a profitable policy.

### Attribution and losses

The experimental audit emits specific portfolio rejection codes and numeric
context for limits, capital, cash, exposure, filters, depth, price movement
and timing. scripts/review_paper_losses.py produces a per-trade timeline and
loss classification for each existing paper policy. The legacy baseline had
four unhedged settlement losses totaling -$2.99. Prearmed had one HYPE
settlement loss of -$1.12. Other variants also experienced settlement losses
and one sell-stop exit. Some legacy records lack individual fill fees, so
precise fee attribution is unavailable. Policies share markets and their
losses must not be added as independent results.

In the same observed shadow window prearmed realized +$0.96 versus -$1.19
for control. The common XRP and BNB markets contributed approximately
+$1.02 and +$0.76 to the difference, with unique DOGE and HYPE positions
contributing +$0.37 net. Position sizes and entry selection also differed.
Under conservative execution prearmed was +$0.68 and control +$0.40;
under severe assumptions prearmed was -$0.57 and control +$3.02.
The assumptions change which trades execute. This small sample does not
establish a durable prearming advantage or queue priority.

### Reporting

The Windows task PolyReversal Daily Research Report runs at 00:20 local
time while the current user is signed in. It was started manually and
returned success. It writes UTC-day paper P&L, cumulative equity, open
positions, watermarks and data-quality diagnostics to reports/daily.
Incomplete days are marked. It requires no active Codex session. The
installer refuses to replace an existing task.

### Independent review

DeepSeek DeepThink reviewed sanitized strategy descriptions. Its warnings
about quote age, queue uncertainty, adverse selection, partial fills and
unmatched settlement exposure are useful. Quote depth alone cannot establish
queue position. Its expected-value expression needs the failure probability
and conditional payoffs. A general convex-loss claim is unsupported for
bounded binary outcomes, and smaller orders do not necessarily reduce
adverse selection. Maker rebates are not guaranteed. No credentials or
private source were supplied. The quote persistence study below tests a
limited observable implication using public data.

### Reproduce

Run from the repository root with the local Python runtime.

~~~powershell
.\.runtime\python.exe -B -m unittest discover -s tests
.\.runtime\python.exe -B scripts/evaluate_experimental_risk.py
.\.runtime\python.exe -B scripts/review_paper_losses.py
.\.runtime\python.exe -B -m polyreversal.daily_research_report
.\.runtime\python.exe -B scripts/fetch_openmarket_quotes.py --days 30 --workers 4
.\.runtime\python.exe -B scripts/analyze_openmarket_quotes.py
~~~

The public quote analysis requires DuckDB. Research output is local and
should be regenerated as needed. The scheduled task can be inspected with
Get-ScheduledTask and removed with Unregister-ScheduledTask.

## Accelerated historical campaign

The campaign uses read-only source databases and paper-only replay. The
frozen forward policies and their state remain separate. Existing archives
have already been inspected and count as development evidence.

### Independent DeepSeek review

DeepThink was enabled for the sanitized review.
The reviewer highlighted selection on completed pairs, missing paths,
unhedged settlement losses, fee regimes, stale quotes and queue uncertainty.
Its suggestion to account for every attempt is supported by the observed
loss ledgers and the quote study. We measured delayed displayed depth and
per-leg fees in historical_reversal_stats. This cannot verify actual fills.
The reviewer sometimes called the 13 quote candidates completed trades.
They are quote proxies. A causal waiting rule is not itself look-ahead;
using the future pair outcome to select initial entries would be.
Its suggested live randomized experiments are outside the paper-only scope.
Claims about oracle methodology, fee regimes and venue timing require
market-specific verification. No rebates or live execution are assumed.

### Public data

[Obadiaha](https://huggingface.co/datasets/obadiaha/polymarket-crypto-5m-15m)
declares MIT. The audited March 6 sample contains 304,067 book rows across
1,548 markets, including 124,311 15-minute rows. Median per-token spacing
was about 10 seconds and the 95th percentile about 13.3 seconds. Depth is
present, but the sample lacks an independently verified token-to-outcome
mapping. Do not use it for executable P&L until that mapping is established.
The available book partitions do not demonstrate 90–180 complete days.
The headline row count includes other data types.

[Aliplayer](https://huggingface.co/datasets/aliplayer1/polymarket-crypto-updown)
declares MIT. A BNB 15-minute WebSocket sample had 9,190 rows, 97 markets
and 194 tokens with explicit outcome mapping and top-of-book sizes.
It does not provide full depth in that partition. Some market metadata
has unknown fee rates and unresolved labels. Verify outcomes and timing
before importing. Source timestamps and observed receipt times have
different meanings.

The [official fee documentation](https://docs.polymarket.com/trading/fees)
describes match-time fees. Archived fee rates in this project are assumptions
where the source omitted the historical schedule. Book sizes and fills
remain simulated. Sources may have missing intervals, delayed labels,
mirrored books and nonrandom sampling. No historical archive establishes
queue priority or actual fills.

### Reversal opportunity study

On the PolyOrderbooks archive, 247 first-cheap signals yielded 147
censored paths, 30 unfilled entry quotes, 57 without a pair quote and
13 delayed depth-supported pair quotes. The mean candidate profit was
$3.39 for five shares and the mean delay 425 seconds. These are isolated
quote proxies, conditional on availability, and exclude portfolio
competition. They do not establish net profitability. The report groups
results by coin, UTC hour and pre-entry price range.

The continuous replay preserves cash and losses across markets and days.
Its recorded resolution timestamps include conservative importer delays
of 24 hours for Gensx and PolyOrderbooks. Those delays are assumptions
and can materially constrain capital. Archive gaps are not zero-opportunity
days. Reported elapsed-calendar averages include gaps, and observed
days are reported separately. Historical results remain exploratory.

### Experiment registry

- Continuous replay v1 uses prearmed and the isolated daily-risk guard, base
  and conservative execution. Fixed defaults, no parameter search.
- Quote persistence v1 uses the first BTC ask at or below $0.20, opposite
  quote age bands 0–1, 1–5 and 5–15 seconds, horizons 1, 3 and 10 seconds,
  and the assumed 0.05 fee rate. The outcome is an affordable quote at
  the horizon with the original entry quote still available. It is a
  quote proxy, not an executed trade. No strategy is selected from it.
- OpenMarket partitions before 2026-03-02 are development, 2026-03-02 through
  2026-03-10 validation, and 2026-03-11 onward the reserved quote-only test.
  Dates without partitions are absent. Freeze these rules before test.
  The source is top-of-book only and cannot validate portfolio profitability.

### Run and resume

From the repository root, start the paper supervisor only if no existing
supervisor is running.

~~~powershell
.\.runtime\python.exe -B -m polyreversal.supervisor
~~~

Run the historical campaign separately without touching the live database.

~~~powershell
.\scripts\run-historical-campaign.ps1
.\scripts\run-historical-campaign.ps1 -Resume
~~~

The campaign uses a local checkpoint and refuses to resume if source file
metadata, policy settings or Python implementation changes. Choose a new
checkpoint name in the script for a genuinely new campaign. The wrapper
replays all policies, reruns the PolyOrderbooks reversal study and audits
its desirable candidate graphs. It requires the local archives and frozen
payoff artifact. Existing collectors can continue independently.

# PolyReversal

Local research and paper-trading tools for 15-minute Polymarket crypto Up/Down markets. The strategy attempts to buy complementary shares at different times. A reversal can fail and the first leg can lose its entire cost.

**Research status:** No statistical advantage or daily profit has been demonstrated. The $2/day target is a hypothesis. The included demo uses synthetic data.

## Local setup

Requires Python 3.12 or newer. From this directory on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m polyreversal demo --output reports/demo.json
```

The workspace installation may also have an ignored `.runtime\python.exe`. Use it in place of the virtual environment interpreter if desired. On macOS/Linux use `.venv/bin/python`.

### Start the local paper system

After setup, run `.\scripts\start-paper.ps1` from the project directory. The dashboard is at [http://127.0.0.1:8765](http://127.0.0.1:8765). Press Ctrl+C to stop the supervised services. Use `-Port`, `-Database` or `-Reference none` to override defaults. The supervisor runs paper execution only and refuses to start against an active database or occupied port.

The targeted follow-up investigation and reproducible commands are in [docs/targeted-validation.md](docs/targeted-validation.md).

## Collect and research

Run one collector in a terminal. Both commands discover the current interval for BTC, ETH, SOL, XRP, DOGE, HYPE and BNB. Use `--coins BTC,ETH` to restrict the list.

```powershell
.\.venv\Scripts\python.exe -m polyreversal stream
# Alternatively, poll the public books:
.\.venv\Scripts\python.exe -m polyreversal collect
```

The stream rebuilds books after disconnects or detected sequence gaps. Snapshots are sampled every two seconds by default. Resolved outcomes are fetched from Gamma after expiry. Data is stored in `data/polyreversal.sqlite` with WAL enabled. Keep the collector running to build a dataset. Public price-history endpoints cannot reconstruct historical executable book depth, so a 30-day tick dataset is not included.

Optional reference feeds run in another terminal:

```powershell
.\.venv\Scripts\python.exe -m polyreversal feed binance --coins BTC,ETH
.\.venv\Scripts\python.exe -m polyreversal feed chainlink --coins BTC
```

Binance spot is supplemental and is labeled as such. The Chainlink command uses the authenticated PolyBolt 60-second TWAP channel and requires operator-provided `POLY_API_KEY`, `POLY_API_SECRET`, `POLY_API_PASSPHRASE` and `CHAINLINK_API_KEY` environment variables. This authenticated path requires verification with a valid account. Check each market's resolution rules and source before treating any feed as authoritative. The collector attaches a single source only when both the current and opening observations are within five seconds of their timestamps. Missing references leave the corresponding score inputs neutral. Actual market outcomes drive settlement.

```powershell
.\.venv\Scripts\python.exe -m polyreversal backtest --config config.example.json --output reports/backtest.json
.\.venv\Scripts\python.exe -m polyreversal analyse --output reports/reversals.json
.\.venv\Scripts\python.exe -m polyreversal evaluate-scores --output reports/score-evaluation.json
.\.venv\Scripts\python.exe -m polyreversal optimize --output reports/optimization.json
# Larger search across exit policies, wait times and score thresholds:
.\.venv\Scripts\python.exe -m polyreversal optimize --extended --output reports/extended.json
```

Optimization splits by interval start into chronological 60% training, 20% validation and 20% test groups. Training ranks candidates, validation selects from the top ten, and the test set is evaluated once. Repeatedly tuning against the test set invalidates its holdout role. Reports include per-coin P&L, completion rate, average wins and failures, settled drawdown, profit factor, daily P&L, losing streak and an illustrative daily-bootstrap ruin estimate.

## Live-data shadow validation

Run a time-limited public-feed experiment with simulated orders and no wallet credentials.

```powershell
.\.venv\Scripts\python.exe -m polyreversal.live_validation --seconds 1200 --settle-wait 120
```

The run records its own SQLite database and writes a JSON report. Outcomes are reconciled using labeled final token payouts, with Gamma as a fallback. Unresolved positions remain open at cost in the report. Short runs test the integration and execution model; they cannot establish a trading advantage. Use the longer validation period described in the development plan for that assessment.

For a 30-day local collection campaign, run `python -m polyreversal.campaign`. Use `--status` to inspect progress and `--stop` to stop it. After a restart, use `--resume` with the same database. The deadline is persisted and downtime is recorded. The computer must remain online for collection. The campaign records public books for later paper replay and submits no orders.

The campaign also advances independent paper portfolios for the baseline, 0.60 and 0.75 score gates, and a 0.60 gate with drawdown control. Inspect `--status` for current results and `--audit` for reference coverage and internal snapshot gaps. These portfolios are exploratory until evaluated on independent periods.

Add `--reference binance` for supplemental spot prices sampled at most once per second. Use `--reference chainlink` with the authenticated environment variables described above for the Chainlink TWAP feed. Check the source against each market's rules.

## Paper operation

### Capital sizing

Equity sizing is the default in backtests, analysis, optimization and paper trading. The shared policy uses cash plus the acquisition cost of remaining shares. It compounds realized gains and reduces subsequent allocations after losses. Open shares are carried at cost, so this is not a liquidation-value estimate.

| Cost-basis equity | Initial budget | Market exposure limit | Cash reserve | Daily loss limit at day open |
|---:|---:|---:|---:|---:|
| $25 | $2 | $5 | $10 | $2 |
| $50 | $4 | $10 | $20 | $4 |
| $100 | $8 | $20 | $40 | $8 |

The cash reserve has a $10 minimum. Daily loss limits use equity at the first observed event of each UTC day and remain fixed for that day. Available cash and reservations for existing positions can prevent entry. The percentages are experimental defaults and should be validated with real data.

Configure `initial_fraction`, `exposure_fraction`, `reserve_fraction` and `daily_loss_fraction` in the JSON configuration. Set `sizing_mode` to `fixed` to use `initial_budget`, `max_exposure` and `daily_loss` as fixed dollar limits. The `reserve` field is the cash floor in equity mode and the cash reserve in fixed mode. Existing paper runs created before equity sizing require `"sizing_mode": "fixed"` to resume with their original sizing.

Trade reports include entry equity, budget limit, exposure limit and first-leg cost. Use those fields to inspect sizing across assets and outcomes.

Preview the limits for other balances with `python -m polyreversal sizing --balances 15,25,50,100`. Add `--config config.example.json` to preview a custom configuration.

An optional proportional drawdown controller reduces new position budgets as cost-basis equity falls from its high-water mark. Set `controller` to `drawdown` to enable it. At the default 20% drawdown scale, a 10% drawdown halves new budgets, subject to the 25% minimum scale. Existing positions and reserve requirements are unchanged. The controller does not predict reversals. Compare it with the baseline using `python -m polyreversal compare-controller` on the same recorded data. Evaluate on unseen periods before selecting it.

With a collector running, start these commands in separate terminals.

```powershell
.\.venv\Scripts\python.exe -m polyreversal paper --config config.example.json
.\.venv\Scripts\python.exe -m polyreversal serve
```

Open [local status](http://127.0.0.1:8765). The stop button halts paper replay at the next update. To resume, run `python -m polyreversal resume` and start the paper command again. The paper run begins at its first start time and reconstructs its positions from stored snapshots on restart. Configuration is fixed for that run. Use a separate database with `--db path` before the command for a new run. The status server binds to loopback.

## Historical imports

Use `python -m polyreversal import records.jsonl`. Each line is a JSON object with a `type`. Import market records before their outcomes:

```json
{"type":"market","market":"example","slug":"example","coin":"BTC","start":1700000000,"end":1700000900}
{"type":"snapshot","market":"example","coin":"BTC","start":1700000000,"end":1700000900,"ts":1700000010,"fee_rate":0.05,"up":{"asks":[{"price":0.2,"size":30}],"bids":[{"price":0.18,"size":20}]},"down":{"asks":[{"price":0.82,"size":20}],"bids":[{"price":0.8,"size":20}]}}
{"type":"outcome","market":"example","outcome":"DOWN"}
```

Use real timestamped depth and actual resolved outcomes for research. Optional snapshot fields are `underlying`, `opening`, `reference_source` and `volume`. Volume represents non-overlapping underlying volume since the previous observation. Prices are in dollars per share, sizes in shares, times in Unix seconds and fee rates as fractions. The sample above illustrates the format only.

## Model and limitations

- Orders use later snapshots after configurable latency and consume visible depth up to the limit. Partial fills are supported. A snapshot cannot establish queue position or guarantee a fill.
- The fee model uses the market's recorded taker rate and the documented price curve. It approximates multi-level fills using the average price. Rebates, gas and other transaction costs are excluded.
- The simulator reserves capital for the second leg and enforces position, exposure and realized daily loss limits. Completed pairs are assumed immediately redeemable without a merge charge. Unhedged positions use actual outcomes after a configurable settlement delay. This is an optimistic operational assumption.
- The rule score uses trailing indicators, opening crossings, book imbalance, time, liquidity and a smoothed historical completion rate. It is a heuristic score, not a calibrated probability. OHLC ATR and ADX approximations are available in the feature module; score inputs depend on reference availability.
- Exit policies compare holding, selling available first-leg bids and buying a controlled-loss hedge. Risk exits can fail to fill. Drawdown is measured on settled equity with open positions carried at cost. The bootstrap uses active-day results and ignores intraday ruin and changing regimes.
- Paper portfolios advance incrementally from persisted checkpoints. A full replay can independently verify their results. It does not send orders or hold wallet keys.
- No production execution, wallet integration or full commercial dashboard is included. Those remain gated on credible out-of-sample results and at least 30 days of paper validation. Geographic and account eligibility must be verified by an operator before any future live integration.

## References

- [Polymarket market data](https://docs.polymarket.com/market-data/realtime-data)
- [Market fee configuration](https://docs.polymarket.com/market-data/market-details)
- [Trading fees](https://docs.polymarket.com/trading/fees)
- [Order books](https://docs.polymarket.com/concepts/prices-orderbook)

API schemas can change. Run the tests and verify market rules and fee schedules before relying on results.

## Accelerated historical validation

See [the campaign assessment](docs/accelerated-campaign.md) for results,
limitations and reproducible commands. The paper-only $2/day target remains
unverified. Run the resumable historical campaign with
`./scripts/run-historical-campaign.ps1`.

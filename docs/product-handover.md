# Paper product handover

## Start and operate

From the project directory in PowerShell, install the package in a Python 3.12+ environment if needed.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\scripts\start-paper.ps1 -Port 8766
~~~

The wrapper uses .venv or the existing .runtime installation. Default database is data/predictor-live.sqlite. Use the same database and configuration on restart. Do not start a second supervisor against it. The current supervised instance, when running, serves http://127.0.0.1:8766. The optional frozen sequence is enabled with the direct command below after stopping the existing instance.

~~~powershell
.\.runtime\python.exe -B -m polyreversal.supervisor --db data/predictor-live.sqlite --port 8766 --sequence data/frozen-sequence-v1.json --reference binance --logs reports/supervisor
~~~

Press Ctrl+C in the supervisor terminal to stop its children. The dashboard stop control requests a paper stop. Allow shutdown to finish before restarting. For monitoring, open the dashboard or run

~~~powershell
python -m polyreversal.readiness --db data/predictor-live.sqlite
python -m scripts.forward_target_status
python -m polyreversal.recovery_guard --db data/predictor-live.sqlite
~~~

Logs are under reports/supervisor. A failed recovery guard requires investigation of persisted state and source changes. Preserve the database and WAL files. Never delete a live database to clear a lock.

## Verified reliability

The observed lock was an SQLite writer collision at bot event insertion. The dashboard previously opened a writable Store and initialized schema on each status request. The status endpoint now opens SQLite read-only and writers use a bounded 30-second busy timeout. An isolated concurrent writer test holds a transaction and verifies a second writer succeeds after release. This establishes the short-lock case, not indefinite contention resilience.

The supervised services were stopped and restarted gracefully against the same database. The recovery guard passed and the dashboard returned running status with fresh heartbeats and snapshots. Existing portfolios were retained. The full suite passed 432 tests. WebSocket sequence-gap detection and reconnect/fallback paths are covered by code and tests; a live network outage was not deliberately induced. Settlement reconciliation is checked by the recovery guard and regression suite. Network, power, disk capacity and upstream outages remain operational risks.

The read-only SQLite `quick_check` returned `ok`. Queries found zero duplicate snapshot keys and zero duplicate event keys. The dashboard API returned HTTP 200 with the new capital and health fields. These checks cover the current database and restart, not prolonged uptime. The original lock's precise competing writer was not recorded, so the dashboard write path is a plausible contributor.

## Sizing and execution

The prearmed replay's scheduled pair target of 0.97 plus the 0.05 fee-rate bound gives 0.995 per share. At a 20% gross exposure cap, five shares require equity of at least $24.875. At $25 the cap permits 5.02 shares after rounding, subject to the entry budget, reserve, liquidity and other limits. After a loss below the threshold the prearmed gross sizing can lock out subsequent orders. This is an intentional constraint interaction. The ordinary baseline uses its configured 0.80 target, so its corresponding bound differs. No limits were relaxed.

The engine models fees, depth, latency, reservations and settlement. Actual exchange queue priority and fills are unknown. The dashboard estimates liquidation P&L from fresh bid depth and fees; it reports unavailable when a reliable mark cannot be computed. Scanner reasons are preliminary checks, not persisted exchange rejection reasons. Historical full rejection journals remain a limitation.

## Loss investigation

See [trade-by-trade evidence](trading-loss-root-causes.json). Baseline losses at the audit checkpoint are shown below. Entry asks are observed decision quotes. Target is the fee-aware complementary buy limit calculated from recorded first cost. Minimum is the lowest observed complementary ask during the configured wait. All six settled against the entry side.

| Asset / side | Entry ask | Hedge target | Opposite minimum | Settlement | Net |
| --- | ---: | ---: | ---: | --- | ---: |
| DOGE DOWN | .11 | .6970 | .900 | UP | -0.6266 |
| HYPE DOWN | .03 | .7679 | .975 | UP | -0.1881 |
| DOGE UP | .19 | .6262 | .800 | DOWN | -1.0285 |
| SOL UP | .19 | .6061 | .820 | DOWN | -1.1492 |
| HYPE DOWN | .19 | .6363 | .860 | UP | -0.8809 |
| SOL DOWN | .20 | .5960 | .810 | UP | -1.1007 |

The recorded opposite asks started high and remained above target in the observed window. No target crossing was observed, so the unhedged leg settled at zero. This is evidence of strategy failure on sampled books, not proof of a missed executable hedge or a predictable entry error. Gaps can hide movement. Older trades lack individual fill records, limiting exact execution attribution. No order logic was changed.

## Remaining limitations

Paper profitability is unproven. Data gaps, reference mismatch, uncertain historical fee schedules, unobserved queue priority and delayed resolution affect results. The dashboard's scanner screening is approximate and does not journal every rejected order. Long-duration uptime remains unverified. No wallet or real-money execution is implemented.

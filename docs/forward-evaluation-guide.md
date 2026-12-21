# Forward evaluation guide

## Local operation

The existing paper application and portfolios remain intact. The new journal runs a prearmed baseline and the frozen payoff policy independently from $25 each. It reads the collector database read-only and writes its own SQLite state. It has no order submission or wallet connection. A Python worker was started separately during handover. Its output is in reports/strategy-forward-worker.out.log and reports/strategy-forward-worker.err.log.

The local supervisor will also manage the worker on its next normal startup when data/payoff-policy-v1.json exists. Do not start a second worker while the existing one holds its lock. To run manually after the current worker has stopped, use

~~~powershell
.\.runtime\python.exe -B -m polyreversal.strategy_forward --interval 60
~~~

To stop a foreground worker press Ctrl+C. For the background worker started at handover, stop its Python process using the Windows process ID 18588 if that ID still belongs to the strategy_forward command. Verify the command line before stopping it. The supervisor can restart an owned worker, so stop the supervisor normally if it owns the worker.

## Reports

The worker writes reports/strategy-forward.json every 60 seconds. The dashboard comparison reads the report and shows its freshness. The report includes current settled P&L and horizons of 24 hours, 3 days, 7 days and 14 days. A checkpoint has complete=false until the watermark passes its end. Open positions are excluded from settled P&L. A completed time window does not establish complete market coverage or statistical significance.

Read the saved report without running another worker

~~~powershell
Get-Content reports/strategy-forward.json -Raw | ConvertFrom-Json
~~~

To perform a single update and generate the same report after stopping the worker

~~~powershell
.\.runtime\python.exe -B -m polyreversal.strategy_forward
~~~

The SQLite journal data/strategy-forward.sqlite contains signals, events, closed trades and resumable checkpoints. Signals include causal features and the frozen payoff recommendation. Events record simulator order attempts, fills, rejection reasons and transitions when the simulator emits them. Closed trade records retain fill and settlement timelines. The event stream is a simulation record and does not prove venue execution. Check the source collector and report watermark for gaps. Journal recommendations can differ from actual execution because risk controls may reject an entry.

The comparison starts at the journal initialization watermark, ten seconds behind local time. Policy and implementation signatures prevent silently changing an existing evaluation. A changed policy requires a new state file and a separately documented start. Keep the old state and artifact. The current paper bot is untouched.

## Reproduce bounded studies

~~~powershell
.\.runtime\python.exe -B -m polyreversal.probability_benchmark --db data/predictor-live.sqlite --cutoff 1797824000 --output reports/probability-benchmark-phase2.json
.\.runtime\python.exe -B -m polyreversal.lag_imbalance_study --db data/predictor-live.sqlite --cutoff 1797824000 --output reports/lag-imbalance-phase2.json
.\.runtime\python.exe -B -m polyreversal.complement_ioc_study --db data/historical-polyorderbooks-15m.sqlite --cutoff 1797824000 --output reports/complement-ioc-historical-phase2.json
.\.runtime\python.exe -B -m scripts.build_strategy_comparison
.\.runtime\python.exe -B -m unittest discover -s tests
~~~

The comparison builder uses checked-in evidence. Reruns against a changing database can differ. The IOC historical replay takes roughly 30 seconds on the tested machine. No premium service is required.

## Interpretation

Compare paired daily net P&L, signals, rejects, fees, open exposure and loss tails. Look for missing data and minimum-size lockouts. The first 14 days are descriptive checkpoints. Use at least 30 independent daily blocks as an initial planning floor and estimate power from observed paired daily variance. Avoid tuning on the forward window. A change creates a new experiment. No automatic promotion or real-money trading is enabled.

## Low-usage commands

The following local Python command reads the saved evidence and current report. It requires no Codex session to keep the worker running.

~~~powershell
.\.runtime\python.exe -B -m scripts.phase2_status
~~~

To reproduce the shared-capital directional study

~~~powershell
.\.runtime\python.exe -B -m polyreversal.directional_portfolio --db data/predictor-live.sqlite --cutoff 1797824000 --output reports/directional-portfolio-phase2.json
~~~

Stop the standalone worker before starting a supervisor that will own it. A worker already holding the lock prevents a competing supervisor from starting.

## Checkpoint reports

Generate a read-only report directly from the journal. Select 1, 3, 7 or 14 days.

~~~powershell
.\.runtime\python.exe -B -m polyreversal.forward_performance_report --days 1 --output reports/forward-1d.json
.\.runtime\python.exe -B -m polyreversal.forward_performance_report --days 3 --output reports/forward-3d.json
.\.runtime\python.exe -B -m polyreversal.forward_performance_report --days 7 --output reports/forward-7d.json
.\.runtime\python.exe -B -m polyreversal.forward_performance_report --days 14 --output reports/forward-14d.json
~~~

Some rejection details are unavailable when the existing simulator suppresses repeated audit events. The report exposes recorded event counts and leaves unobserved reasons unknown.

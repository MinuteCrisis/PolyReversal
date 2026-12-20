# Single-leg recovery study

Run from the project root.

```powershell
.\.runtime\python.exe -m polyreversal.pair_recovery_study --db data/historical-gensx.sqlite --output reports/pair-recovery-gensx.json
```

At the first fee-adjusted complementary quote under the ceiling, the replay
submits two independent FOKs with one second of latency. If one fills, compare
holding to settlement, selling at the observed bid with a delayed FOK, and
attempting a delayed complementary purchase within the original ceiling.
Each recovery policy makes at most one executable attempt. Missing or stale
execution observations are censored. Compare `common_pnl` on the same signals.

The Gensx archive produced 30 signals, including 22 single-leg fills. On 29
common evaluable signals, simulated P&L was -$14.03 for holding, -$1.77 for
selling and -$6.42 for hedging. The local recorded data produced no qualifying
signals at the 0.99 ceiling. A second archive produced two signals and one
common evaluable path. These isolated results do not establish a portfolio edge.
Displayed depth, execution timing, queue priority and competing capital remain
unverified. No running strategy is changed by this experiment.

Stress recovery execution with

```powershell
.\.runtime\python.exe -m polyreversal.pair_recovery_study --db data/historical-gensx.sqlite --latency 3 --depth-fraction 0.5 --slippage 0.01 --output reports/pair-recovery-stress-gensx.json
```

Latency applies to both initial orders and recovery. Depth haircut and slippage
apply to recovery only. Recovery can react at the observed initial fill timestamp
and submits one additional order with the specified latency. Slippage is a
per-share adverse cost. In the stress run, 28 signals were comparable. Hold
lost $15.59, sell lost $6.69 and hedge lost $12.02. The changed latency also
changes the initial fill sample.

DeepSeek reviewed the source in DeepThink. Its recommendation to settle on
missing recovery observations was rejected because the missing books cannot
establish that a FOK failed. Stale initial observations are now censored as well.
The comparison remains exploratory and uses isolated capital. A prospective
chronological holdout with execution sensitivity is needed before promotion.

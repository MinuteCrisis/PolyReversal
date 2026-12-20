# Hedge target selection

This experiment compares fixed all-in pair targets of 0.80, 0.90 and 0.97
with a selector trained on previously settled signals. It uses the first
eligible signal per market and selects using the observed hedge gap and
recent opposite-ask movement. It abstains when estimated net return is
nonpositive. Labels enter training only after their recorded availability.

```powershell
.\.runtime\python.exe -m polyreversal.target_selection --db data/predictor-live.sqlite --output reports/target-selection-live.json
.\.runtime\python.exe -m polyreversal.target_selection --db data/historical-gensx.sqlite --max-gap 60 --output reports/target-selection-gensx.json
```

The simulation requires full displayed-depth fills, charges taker fees and
holds unhedged shares to settlement. It assumes a standing hedge after
placement latency and excludes incomplete paths. Each signal has isolated
capital, so the totals are not a $25 portfolio return. Historical observations
and inferred fills have material limitations. The running bot is unchanged.

The initial archive selector earned 22.68 simulated dollars across 1,005
eligible signals, versus 61.77 for the fixed 0.80 target. On 128 eligible
recorded signals the selector lost 8.48 and all fixed targets also lost money.
The selector has no demonstrated advantage and is not promoted.

## Partial hedge sensitivity

```powershell
.\.runtime\python.exe -m polyreversal.target_selection --db data/predictor-live.sqlite --output reports/target-selection-partial-comparison.json --compare-partial
```

The optional IOC replay allows partial hedge fills across delayed attempts and
settles residual exposure. Entries still require full displayed depth. Queue
position, entry partials and portfolio capital competition remain unmodeled.
The recorded comparison contained 136 eligible signals after warmup. Both
selectors lost $7.73 in isolated simulations. Fixed-target results varied slightly.
This is research evidence, and the running policy remains unchanged.

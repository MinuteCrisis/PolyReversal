# Exit state study

The study compares fitted wait, hold, hedge and sell decisions after an
initial simulated fill. It adds either signed reference distance or top-three
book imbalance to the existing time and price state. Sparse states shrink
toward the existing state estimate. All decisions use current observations.

```powershell
.\.runtime\python.exe -m polyreversal.exit_state_study --db data/predictor-live.sqlite --output reports/exit-state-live.json
.\.runtime\python.exe -m polyreversal.exit_state_study --db data/historical-gensx.sqlite --max-gap 60 --output reports/exit-state-gensx.json
```

The initial Gensx test used 217 isolated paths. Summed per-share P&L was
6.08 for the base policy, 7.63 for reference, 10.15 for imbalance and 12.17
for holding. These are sums across paths and do not represent portfolio dollars.
The local recorded test used 32 paths and also showed little improvement.
The study did not change running policies. Sparse books, delayed labels,
reference proxies and excluded paths limit inference.

Reports include paired policy-minus-hold differences with descriptive
four-hour block bootstrap intervals. The archive had 22 blocks and the live
test only one, so no interval is reported for the latter. Repeated research on
these periods limits the interpretation of the intervals.

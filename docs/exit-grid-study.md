# Exit grid study

Compare nine bid stops and wait times against holding using the prearmed
portfolio simulator. Each chronological block starts with $25.

```powershell
.\.runtime\python.exe -m polyreversal.exit_grid_study --db data/predictor-live.sqlite --output reports/exit-grid-study-live.json
.\.runtime\python.exe -m polyreversal.exit_grid_study --db data/historical-gensx.sqlite --policies hold sell_0.05_60 --output reports/exit-grid-study-gensx.json
```

The local late block returned +$0.57 base and +$0.03 conservative for a
5-cent stop with a 60-second wait. The base result had five trades. The
conservative early and middle blocks lost $0.76 and $1.09. The selector
had insufficient training trades and fell back to holding.

On the separate Gensx archive the same candidate lost $0.62 in the late
conservative block, versus a $1.97 loss for holding. Holding earned $5.86
in the middle conservative block, where the stop earned $0.74.
These results suggest a risk trade-off and do not establish a profitable rule.

Selection uses early and middle block results. Settlements may cross block
boundaries, and these historical periods have been inspected previously.
The comparison is exploratory. No running policy was changed.

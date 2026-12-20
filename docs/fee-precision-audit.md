# Paper fee precision audit

Polymarket documents five-decimal fee precision in its
[fee reference](https://docs.polymarket.com/trading/fees). Compare saved
closed-trade fees with two assumed rounding groupings using

```powershell
.\.runtime\python.exe -m polyreversal.fee_precision_audit
.\.runtime\python.exe -m polyreversal.fee_precision_audit --state data/prearmed-budget-shadow.sqlite
```

The audit reads the recorded market fee rate at each fill timestamp. It reports
rounding per displayed level and per simulated fill, using decimal half-up
rounding. Actual match grouping and tie handling require exchange evidence.
The adjustments exclude open positions and do not rerun capital sizing.
Missing snapshots and legacy trades are counted separately.

The execution stress report also includes market-level realized P&L changes,
recorded fill details and unmatched closes for each stress scenario.

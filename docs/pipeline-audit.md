# Stage-by-stage paper verification

Run all checks or inspect one component from the project root.

```powershell
.\.runtime\python.exe -m polyreversal.pipeline_audit --stage all --output reports/pipeline-audit-prearmed.json
.\.runtime\python.exe -m polyreversal.pipeline_audit --stage hedges --output reports/pipeline-hedges.json
```

Stages are independent and read the saved paper checkpoint and source database.
`data` checks snapshot parsing and timestamps. `reference` counts source labels
and flags missing Chainlink TWAP coverage. `signals` checks recorded timelines
and entry price/time bounds. `execution` checks each recorded fill against its
book and fee. `hedges` checks opposite-side quantities and groups realized P&L
by outcome. `accounting` reconciles cash, equity and closed trade totals.

A passed stage covers only the checks listed. Signal timelines omit unfilled
orders. Individual depth checks do not verify queue priority, shared liquidity
or live execution. Source labels do not prove settlement alignment.

The initial audit passed the saved snapshot, timeline, fill, hedge and accounting
checks. Reference alignment was insufficient. The prearmed sample contained
three paired trades totaling +$2.08 and one settlement loss of $1.12. The
small sample cannot establish profitability.

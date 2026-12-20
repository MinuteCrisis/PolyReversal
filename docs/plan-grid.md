# Original strategy parameter grid

Run the exact portfolio simulator over the original entry prices, combined cost targets and minimum remaining times.

```powershell
python -m polyreversal.plan_grid --db data/predictor-live.sqlite --output reports/plan-grid.json --workers 8
```

The 192 valid configurations use a chronological training, validation and test split. Labels not available by a split boundary are excluded from earlier blocks. Training runs in separate processes, with up to four workers by default. Each worker holds a copy of the training books, so choose a worker count appropriate for available RAM. Validation selects among the ten best training configurations using net profit less settled drawdown. The final test block is held out of selection. The tool does not modify running policies.

Recorded book gaps and simulated fills limit inference. Repeated research on the same final block compromises its independence. Use fresh forward paper observations for confirmation.

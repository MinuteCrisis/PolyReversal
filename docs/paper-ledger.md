# Paper execution ledger

Export a persisted paper policy to CSV from the repository root.

```powershell
python -m polyreversal.paper_ledger --policy baseline --output reports/baseline-ledger.csv
python -m polyreversal.paper_ledger --db data/prearmed-hedge-shadow.sqlite --shadow --policy prearmed --output reports/prearmed-ledger.csv
```

The CSV includes transitions, simulated fills with fees, and open and
closed position summaries. The database is opened read-only. Legacy
trades without fill records have no fill rows. Each policy represents
an independent portfolio. Timestamps are Unix seconds.

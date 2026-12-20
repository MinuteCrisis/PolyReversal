# Parallel local research

`./scripts/research-tools.ps1 -Action Test` runs test modules across
four subprocesses. Use `-Action SerialTest` for the original serial
unittest runner when diagnosing order-dependent failures.

Run independent historical entry studies together with

```powershell
python -m polyreversal.batch_studies data/historical-gensx.sqlite data/historical-polyorderbooks-15m.sqlite --workers 2 --fee-scenario current_category
```

Each worker creates a disk-backed temporary time index. Allow temporary
disk space approximately proportional to the source archives. Use
`--no-index` to avoid those copies. Source databases remain read-only.
Outputs are written independently under `reports/batch`.

On the local machine, the four-worker test run took about four seconds
versus eight seconds serially. Timings vary with other workloads.
Parallel execution cannot shorten the required forward observation window.

## Profiling and replay

Measure bounded local diagnostic tasks with

```powershell
python -m polyreversal.workflow_profile --tasks pnl readiness fill_audit forward_status --timeout 15
```

To measure the full historical scan and research cycle separately, run

```powershell
python -m polyreversal.workflow_profile --tasks opportunity_audit research_cycle --timeout 120
```

These commands write their reports to a temporary directory. The full scan
grows with the snapshot history. The supervised research cycle runs every
30 minutes by default. Forward validation requires elapsed market time even
when replay and tests run in parallel.

The P&L report caches market history within each report run. On the measured
dataset this reduced report time from 3.585 to 1.089 seconds with identical
loss-report output.

For the combined prearmed budget study, use `--workers 2` for parallel
policy replay or `--workers 1` for serial replay. The Gensx benchmark took
42.42 seconds with two workers and 63.94 seconds serially, with identical
results apart from the run timestamp. Each worker uses a temporary disk index.

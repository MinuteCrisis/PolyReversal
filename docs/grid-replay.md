# Grid-constrained research replay

Run `python -m polyreversal.grid_replay --db data/predictor-live.sqlite --output reports/grid-replay.json`.
Orders without recorded tick metadata are blocked. For an explicitly
hypothetical sensitivity run, add `--assumed-tick .01`. This assumption
applies only where metadata is missing.

The replay rounds limit prices and submitted quantities, checks the minimum
order size, rejects off-grid book levels, and shares the original liquidity
ledger. It uses the base execution scenario and category fee assumptions.
It cannot establish queue priority or actual fills. It runs in a separate
process and leaves frozen forward policies unchanged.

The 20 December assumed-cent run produced the same losses as the original
in all three chronological blocks. No recorded tick metadata was present
in the 88,922 snapshots checked, so the assumption remains unverified.

Inspect live tick coverage with `python -m polyreversal.grid_coverage --minutes 5`.
The updated collector was restarted and verified to record tick metadata.
One check found 308 sides with valid grids, with 12 lacking asks. Older
observations in the same window still lacked tick metadata.


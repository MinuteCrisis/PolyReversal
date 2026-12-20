# First-entry stopping experiment

The experiment fits a backward, finite-horizon entry policy using
precomputed candidate outcomes. At each observed 60-second stage it compares
estimated net P&L from entering with the value of waiting for a later
candidate or abstaining. State estimates shrink toward the stage mean.

Run `python -m polyreversal.entry_stopping --cache data/sequential-gensx-gap60.jsonl --output reports/entry-stopping-gensx.json`.

Training labels must be available before the chronological test cutoff.
Evaluation chooses the first qualifying action using the fitted table.
Unfilled entries have zero P&L. The cache excludes incomplete market paths,
which can bias results. The experiment omits shared portfolio constraints and
is not connected to the running bot.

The initial held-out archive test selected 163 of 329 markets and produced
$15.49 in isolated simulated P&L versus $38.69 for first entry. This
result does not support promotion.

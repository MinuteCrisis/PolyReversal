# Walk-forward policy research

Run `python -m polyreversal.walkforward --db data/predictor-live.sqlite --output reports/walkforward.json`.

The evaluator selects among four policies using only labels available at each
fold cutoff. It compares selected and fixed policies with separate $25 starting
balances, reinvesting realized P&L across folds. Each training window starts
with a fresh balance. The default fold spans 12 intervals and the training
window spans 48 intervals.

Fold accounting excludes intervals whose actual resolution was unavailable by
the next boundary. This retrospective exclusion can bias results and makes the
report exploratory. The final fold uses all resolved labels. Continuous
forward paper portfolios provide a stronger test. No live configuration changes.

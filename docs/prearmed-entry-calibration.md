# Prearmed entry calibration

Run `python -m polyreversal.prearmed_entry_calibration --hours 24 --output reports/prearmed-entry-calibration.json`.

The study labels the first eligible signal using the prearmed paper simulator and trains a regularized logistic model on causal entry features. Training and validation labels must have been available before the next chronological segment. The threshold is chosen using validation net P&L. Abstentions count as zero per eligible signal. Incomplete paths and markets beginning before the requested window are excluded.

The initial 24-hour study selected 8 of 41 test signals and lost $1.98 versus $3.08 for the unfiltered signals. Both results were negative. These are isolated simulations with assumed fills, and the policy remains disabled. Validate on fresh data and with shared capital before considering deployment.

Run `python -m polyreversal.entry_portfolio_study --hours 24 --output reports/entry-portfolio-study.json` to compare shared-capital decisions. The initial portfolio replay produced two trades and -$1.29 for both policies. Under conservative execution both lost $1.55. The isolated improvement did not translate into portfolio P&L in this sample. Incomplete markets are excluded from this replay.

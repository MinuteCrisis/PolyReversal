# Historical path gaps and simulated P&L

Run `python -m polyreversal.coverage_pnl_audit --db data/historical-polyorderbooks-15m.sqlite --output reports/polyorderbooks-gap-pnl.json`.

The diagnostic groups first eligible signals by the largest subsequent
book gap, including the gap to expiry. Buckets are disjoint. The grouping
uses future data and cannot be used to select trades in real time. P&L
uses isolated simulated portfolios and may miss movements in gaps.
Unfilled entries remain in the signal counts. Only the bot's seven
configured assets are included.

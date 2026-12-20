# Finite-horizon stopping research

```powershell
python -m polyreversal.stopping_dp --db data/predictor-live.sqlite --output reports/stopping-dp-live.json
```

The model uses 30-second time and 0.1 price buckets. Backward fitted
values compare buying the complementary share, selling the first share,
waiting and holding to settlement. Sparse states shrink toward pooled
time-bucket estimates. Training uses labels available before the test
cutoff. Decision-time action availability uses only the current book.

Entries use a delayed top-level fill with at least five shares. Exit
orders require a later top-level price at least as good as the observed
limit. Failed exit fills continue to the next decision. Paths with gaps
over 15 seconds are excluded. This selection can bias results.
The experiment uses isolated fixed-size positions and assumes complete
fills at displayed depth. It omits portfolio capital competition,
queue position, market impact and partial fills.

The reported P&L sums per-share outcomes across signals. It does not
represent a $25 portfolio balance. The hold comparison uses the same
entries. The experiment does not change running policies.

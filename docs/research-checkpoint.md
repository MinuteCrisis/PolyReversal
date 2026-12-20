# Research checkpoint

## Parameter search

The original 192 valid entry, pair-cost and time-remaining combinations
were evaluated using the recorded-book archive and the live capture.
Neither search selected a policy under the validation criteria.
The archive baseline earned $8.74 on five validation trades and lost
$4.34 on four final-block trades from a $25 starting portfolio.
These simulated results use sparse top-of-book observations and assumed
historical fees. They cannot establish executable returns.

```powershell
python -m polyreversal.plan_grid --db data/historical-gensx.sqlite --output reports/plan-grid-archive.json --workers 4
python -m polyreversal.plan_grid --db data/predictor-live.sqlite --output reports/plan-grid-forward.json --workers 8
```

## Forward selection and execution stress

The archive walk-forward experiment with a 192-interval lookback and
192-interval folds ended at $20.30 for policy selection and $24.41 for
the fixed baseline. Each started at $25. The archive uses a 24-hour
label delay, so boundary exclusions remove many intervals. Shorter folds
can produce no trades at all. Treat the result as exploratory.

```powershell
python -m polyreversal.walkforward --db data/historical-gensx.sqlite --output reports/walkforward-archive-24h-lag.json --lookback 192 --fold 192
python -m polyreversal.stress --db data/predictor-live.sqlite --hours 2 --output reports/stress-recent.json
```

One two-hour live-data replay lost $2.26 under the baseline fill model.
Delay and reduced-depth scenarios also lost money. The sample contained
only two baseline closed trades, so the estimates are highly uncertain.
Continue collecting fresh observations and preserve future holdouts
before promoting any policy.

## Forward validation

The `drawdown_control` policy was frozen on 20 December 2026 for
the fixed UTC window 21 December 2026 through 20 January 2027.
The manifest is `data/forward-drawdown-v3.json`. Earlier manifests
are superseded. Version 3 replays the fixed future window from a fresh
$25 for each policy and checks the paper-run identity.

```powershell
python -m polyreversal.forward_gate --db data/predictor-live.sqlite evaluate --manifest data/forward-drawdown-v3.json
```

The gate checks the running build and policy, paper-run identity,
daily book coverage, settled results and approximate moving-block
bootstrap intervals. It compares the candidate with the baseline.
The research thresholds require at least 80% coverage per asset and
90% average coverage on each day, using a six-second observation hold.
The candidate's mean daily P&L and its improvement over baseline must
both have positive lower bootstrap bounds. These thresholds are
conservative research choices and can be sensitive to missing listings.
Trades are attributed to entry day after settlement. The $2 daily
target is reported separately. A passing statistical gate still
requires operational and operator-eligibility review. No live orders
are enabled by this tool. The 10-minute P&L report includes validation
progress. Run the full evaluation separately after the window ends.
It can take tens of minutes on a month of data.

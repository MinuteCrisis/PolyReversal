# Pair-target comparison

```powershell
python -m polyreversal.pair_target_study --db data/predictor-live.sqlite --hours 6 --output reports/pair-target-recent.json
python -m polyreversal.pair_target_study --db data/predictor-live.sqlite --hours 6 --last-fraction .2 --output reports/pair-target-last20.json
```

The fixed targets are 0.80, 0.95, 0.97 and 0.99 all-in pair cost per
share. Every scenario uses the same resolved book paths and initial
portfolio. Available capital can cause different trades. The scenarios
use one-second latency, three-second latency, and three seconds with
half displayed depth. The last-fraction option starts a fresh portfolio
on the latest fraction of intervals. The historical slice is exploratory;
it is not a fresh forward validation after research review.

The initial six-hour sample lost money at all targets. The 0.99 target
lost about $0.58 under base assumptions and $0.88 with three-second
latency and half depth. The baseline 0.80 lost about $2.45 and $2.39
respectively. Low trade counts, incomplete books and idealized immediate
redemption limit inference. Preserve fresh future data for confirmation.

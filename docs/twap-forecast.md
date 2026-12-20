# TWAP forecast research

```powershell
.\.runtime\python.exe -m polyreversal.twap_forecast --db data/predictor-live.sqlite --output reports/twap-forecast-live.json
.\.runtime\python.exe -m polyreversal.twap_entry_study --db data/predictor-live.sqlite --output reports/twap-entry-live.json
```

The forecast approximates the final TWAP using a zero-drift log-price diffusion.
The integrated variance is derived from Brownian covariance. The model uses a
geometric approximation, a reconstructed Binance opening and exchange timestamps.
Chainlink alignment and local receipt timing remain unverified.

The entry study uses previously available labels to estimate net return by
forecast bucket. Unfilled signals count as zero in the per-signal comparison and
are reported separately. On the recorded sample, 14 signals remained after
warmup, seven filled in simulation, and the gate selected none. Taking all
lost $4.78 in isolated simulations. This result does not demonstrate an edge.

DeepSeek reviewed the source. Its suggestion to exclude unfilled signals
would change the primary metric, so they remain in the signal denominator.
Probability bounds are validated. No running policy was changed.

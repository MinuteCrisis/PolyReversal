# Loss-risk gate research

The gate uses the first recorded signal per market and only outcomes available by the decision timestamp. It groups signals by estimated passage probability, hedge gap and reference availability. It requires at least 30 settled observations in the group, a one-sided Wilson loss bound at or below 20%, and positive historical aggregate P&L.

Run `python -m polyreversal.loss_risk_gate --cache data/sequential-live-v4-cross.jsonl --output reports/loss-risk-live.json`.

The initial run selected zero of 80 live-cache signals and zero of 1,123 Gensx signals. This gate has not demonstrated a profitable trading policy. It remains a research diagnostic. The confidence bound assumes independent observations and does not account for correlated markets or selection bias. Isolated P&L omits capital competition.

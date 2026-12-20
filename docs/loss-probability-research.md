# Loss-probability research

Run `python -m polyreversal.loss_probability_research --cache data/sequential-gensx-gap60.jsonl --output reports/loss-probability-gensx.json`.

The model estimates the probability of negative net P&L from entry-time features. Training and threshold selection use chronological blocks with outcomes available before each boundary. The final block is held out. Unfilled signals remain in the denominator.

On the Gensx held-out block the selected policy earned $25.85 across isolated signals versus $36.05 for taking all signals. The live cache has too few intervals for evaluation. The candidate remains experimental. These figures omit portfolio capital competition and are not achievable-return estimates.

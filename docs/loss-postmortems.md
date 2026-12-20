# Loss postmortems

Run `python -m polyreversal.loss_postmortem --output reports/loss-postmortems.json` to inspect every closed loss in each paper variant. The report includes the trade timeline, settlement outcome, observed hedge quotes and a proposed follow-up test.

Causes are hypotheses. Snapshot gaps can hide prices and full-fill candidates ignore shared liquidity. Variants can contain the same trade. A missing hedge target may reflect an unpredictable market move.

The conservative loss-risk gate was tested on the live cache and Gensx archive. It selected no trades in either dataset. Its zero P&L is abstention and provides no evidence of a profitable predictor. The frozen forward policy remains unchanged. Any candidate fix needs independent chronological portfolio testing before promotion.

Loss postmortems for recorded sales also compare net sale proceeds with the
settlement value of the sold shares. This hindsight comparison helps separate
loss reduction from sacrificed settlement value. It excludes capital reuse
and is never used as an entry-time signal.

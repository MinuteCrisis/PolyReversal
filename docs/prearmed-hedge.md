# Prearmed hedge experiment

The experimental paper policy assumes a hedge limit can rest after
placement latency. It adjusts the pair-cost target at 60, 120 and 180
seconds. It fills only against displayed marketable depth and charges
taker fees. Passive queue priority is not modeled.

Run `python -m polyreversal.prearmed_hedge_shadow --interval 60` for
the persistent comparison. Results are written to
`reports/prearmed-hedge-shadow.json`. The control uses the same
observations and original policy. The separate forward manifest can
be evaluated with `python -m polyreversal.prearmed_forward evaluate
--manifest data/forward-prearmed-hedge-v1.json`.

Historical comparisons were mixed. The candidate remains in paper
research until its frozen forward validation passes. Quote-based
simulation cannot establish live execution or profitability.

## Execution sensitivity

Run `python -m polyreversal.shadow_stress` to replay the saved shadow
window with base, conservative and severe assumptions. The report
includes gross wins and losses, open positions and a comparison of
base replay P&L against the saved result. Conservative execution uses
three seconds of latency, half depth and one cent of adverse price
movement. Severe execution uses five seconds, quarter depth and two
cents of adverse movement.

Run `python -m polyreversal.shadow_fill_audit` to check recorded
closed-trade fills against the contemporaneous books and fees.
These checks do not verify queue priority or actual order execution.

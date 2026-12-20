# Prearmed hedge with daily exposure budget

The paper candidate combines scheduled prearmed hedges with the existing
daily worst-case exposure check. New entries are screened at request and
fill time against realized UTC-day P&L and outstanding worst-case loss.
Complementary shares reduce the outstanding loss estimate.

Run `python -m polyreversal.prearmed_budget_shadow --interval 60` to
maintain the isolated $25 comparison. State and reports use
`data/prearmed-budget-shadow.sqlite` and
`reports/prearmed-budget-shadow.json`. The local supervisor also manages
this worker on its next supervised startup.

The frozen evaluation is `data/forward-prearmed-budget-v1.json`.
Check it with `python -m polyreversal.prearmed_budget_forward evaluate
--manifest data/forward-prearmed-budget-v1.json`. Promotion requires
the complete forward window and strict coverage evidence. The budget
uses simulated cost and settlement assumptions and cannot guarantee
realized losses will stay below the daily limit.

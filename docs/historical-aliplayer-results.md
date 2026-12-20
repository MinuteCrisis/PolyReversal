# Historical portfolio results

Source report: `reports/continuous-aliplayer-causal.json`

Market interval range 2026-04-25T15:15:00+00:00 to 2026-04-25T16:00:00+00:00.
3 observed markets, 2 first-quote eligible markets, 28420 snapshots and 1 observed UTC dates.

Daily metrics include elapsed calendar gaps and delayed settlement dates. Observed dates can be partial. All portfolios start at $25 and compound without resets.

| Policy | Ending | Net | Daily mean | Trades | Days + / − / 0 trades | Drawdown | Worst day | Hedge | PF | Fees | Daily mean 95% block interval |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| prearmed/base | 24.4754 | -0.5246 | -0.2623 | 1 | 0 / 1 / 1 | 0.5246 | -0.5246 | 0.0% | 0.0000 | 0.0226 | — |
| prearmed/conservative | 23.4826 | -1.5174 | -0.7587 | 2 | 0 / 1 / 1 | 1.5174 | -1.5174 | 0.0% | 0.0000 | 0.0616 | — |
| experimental_risk/base | 24.4754 | -0.5246 | -0.2623 | 1 | 0 / 1 / 1 | 0.5246 | -0.5246 | 0.0% | 0.0000 | 0.0226 | — |
| experimental_risk/conservative | 23.4826 | -1.5174 | -0.7587 | 2 | 0 / 1 / 1 | 1.5174 | -1.5174 | 0.0% | 0.0000 | 0.0616 | — |

## Signal and trade economics

Quote-eligible markets include skipped entries. Net per quote is descriptive.

| Policy | Net per eligible quote | Mean winning trade | Mean losing trade |
|---|---:|---:|---:|
| prearmed/base | -0.2623 | — | -0.5246 |
| prearmed/conservative | -0.7587 | — | -0.7587 |
| experimental_risk/base | -0.2623 | — | -0.5246 |
| experimental_risk/conservative | -0.7587 | — | -0.7587 |

## Coin attribution

| Policy | Coin | Trades | Wins | Losses | Net | Fees |
|---|---|---:|---:|---:|---:|---:|
| prearmed/base | BTC | 1 | 0 | 1 | -0.5246 | 0.0226 |
| prearmed/conservative | BTC | 2 | 0 | 2 | -1.5174 | 0.0616 |
| experimental_risk/base | BTC | 1 | 0 | 1 | -0.5246 | 0.0226 |
| experimental_risk/conservative | BTC | 2 | 0 | 2 | -1.5174 | 0.0616 |

## Chronological daily slices

These fixed-policy slices use the same continuous portfolio. They are descriptive and are not independently trained holdouts.

| Policy | UTC dates | Net | Closed |
|---|---|---:|---:|
| prearmed/base | 2026-04-25 to 2026-04-25 | 0.0000 | 0 |
| prearmed/base | 2026-04-26 to 2026-04-26 | -0.5246 | 1 |
| prearmed/conservative | 2026-04-25 to 2026-04-25 | 0.0000 | 0 |
| prearmed/conservative | 2026-04-26 to 2026-04-26 | -1.5174 | 2 |
| experimental_risk/base | 2026-04-25 to 2026-04-25 | 0.0000 | 0 |
| experimental_risk/base | 2026-04-26 to 2026-04-26 | -0.5246 | 1 |
| experimental_risk/conservative | 2026-04-25 to 2026-04-25 | 0.0000 | 0 |
| experimental_risk/conservative | 2026-04-26 to 2026-04-26 | -1.5174 | 2 |

Cost-basis drawdown excludes liquidation marks. Fees cover closed trades. Profit factor is undefined when there are no losses. Bootstrap intervals are descriptive and unreliable with few days and correlated markets. Payoff results before the artifact cutoff are retrospective.

Historical evidence cannot establish live fills or support $2/day. See the research checkpoint for data provenance and assumptions.

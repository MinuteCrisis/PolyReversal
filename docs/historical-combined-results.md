# Historical portfolio results

Source report: `reports/continuous-loss-sized.json`

Market interval range 2026-06-15T00:00:00+00:00 to 2026-08-24T12:30:00+00:00.
2679 observed markets, 2181 first-quote eligible markets, 523038 snapshots and 18 observed UTC dates.

Daily metrics include elapsed calendar gaps and delayed settlement dates. Observed dates can be partial. All portfolios start at $25 and compound without resets.

| Policy | Ending | Net | Daily mean | Trades | Days + / − / 0 trades | Drawdown | Worst day | Hedge | PF | Fees | Daily mean 95% block interval |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| loss_sized/base | 25.4073 | 0.4073 | 0.0057 | 1 | 1 / 0 / 71 | 0.0000 | 0.0000 | 100.0% | — | 0.1693 | 0.0000 to 0.0170 |
| loss_sized/conservative | 16.1306 | -8.8694 | -0.1232 | 10 | 3 / 7 / 62 | 8.8694 | -1.9987 | 20.0% | 0.1080 | 0.8032 | -0.2526 to -0.0178 |

## Signal and trade economics

Quote-eligible markets include skipped entries. Net per quote is descriptive.

| Policy | Net per eligible quote | Mean winning trade | Mean losing trade |
|---|---:|---:|---:|
| loss_sized/base | 0.0002 | 0.4073 | — |
| loss_sized/conservative | -0.0041 | 0.3580 | -1.4205 |

## Coin attribution

| Policy | Coin | Trades | Wins | Losses | Net | Fees |
|---|---|---:|---:|---:|---:|---:|
| loss_sized/base | BTC | 1 | 1 | 0 | 0.4073 | 0.1693 |
| loss_sized/conservative | BTC | 5 | 2 | 3 | -3.2287 | 0.4475 |
| loss_sized/conservative | DOGE | 1 | 1 | 0 | 0.4036 | 0.1162 |
| loss_sized/conservative | ETH | 4 | 0 | 4 | -6.0444 | 0.2395 |

## Chronological daily slices

These fixed-policy slices use the same continuous portfolio. They are descriptive and are not independently trained holdouts.

| Policy | UTC dates | Net | Closed |
|---|---|---:|---:|
| loss_sized/base | 2026-06-15 to 2026-07-27 | 0.4073 | 1 |
| loss_sized/base | 2026-07-28 to 2026-08-10 | 0.0000 | 0 |
| loss_sized/base | 2026-08-11 to 2026-08-25 | 0.0000 | 0 |
| loss_sized/conservative | 2026-06-15 to 2026-07-27 | -1.9987 | 1 |
| loss_sized/conservative | 2026-07-28 to 2026-08-10 | -3.2791 | 2 |
| loss_sized/conservative | 2026-08-11 to 2026-08-25 | -3.5917 | 7 |

Cost-basis drawdown excludes liquidation marks. Fees cover closed trades. Profit factor is undefined when there are no losses. Bootstrap intervals are descriptive and unreliable with few days and correlated markets. Payoff results before the artifact cutoff are retrospective.

Historical evidence cannot establish live fills or support $2/day. See the research checkpoint for data provenance and assumptions.

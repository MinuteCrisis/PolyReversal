# Historical portfolio results

Source report: `reports/continuous-poly-comparison.json`

Market interval range 2026-08-21T00:15:00+00:00 to 2026-08-24T12:30:00+00:00.
265 observed markets, 210 first-quote eligible markets, 109273 snapshots and 4 observed UTC dates.

Daily metrics include elapsed calendar gaps and delayed settlement dates. Observed dates can be partial. All portfolios start at $25 and compound without resets.

| Policy | Ending | Net | Daily mean | Trades | Days + / − / 0 trades | Drawdown | Worst day | Hedge | PF | Fees | Daily mean 95% block interval |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| prearmed/base | 29.8974 | 4.8974 | 0.9795 | 20 | 2 / 3 / 0 | 6.6136 | -2.7835 | 60.0% | 1.5784 | 1.6179 | -2.2307 to 4.2703 |
| prearmed/conservative | 33.0517 | 8.0517 | 1.6103 | 19 | 4 / 1 / 0 | 1.8086 | -1.8086 | 63.2% | 2.4801 | 1.6010 | -0.2120 to 3.7070 |
| experimental_risk/base | 30.6742 | 5.6742 | 1.1348 | 16 | 2 / 3 / 0 | 4.1007 | -1.3629 | 50.0% | 2.3837 | 0.9737 | -1.0536 to 3.4721 |
| experimental_risk/conservative | 24.6831 | -0.3169 | -0.0634 | 5 | 1 / 1 / 3 | 1.8105 | -1.8105 | 60.0% | 0.8250 | 0.3171 | -0.7876 to 0.5974 |
| loss_sized/base | 26.2668 | 1.2668 | 0.2534 | 1 | 1 / 0 / 4 | 0.0000 | 0.0000 | 100.0% | — | 0.2021 | 0.0000 to 0.7601 |
| loss_sized/conservative | 21.8252 | -3.1748 | -0.6350 | 3 | 1 / 2 / 2 | 3.1748 | -1.9993 | 33.3% | 0.1850 | 0.3161 | -1.1789 to 0.0324 |
| payoff/base | 26.9687 | 1.9687 | 0.3937 | 10 | 3 / 1 / 1 | 2.2049 | -2.2049 | 80.0% | 1.8929 | 0.7446 | -1.0676 to 1.8322 |
| payoff/conservative | 24.1814 | -0.8186 | -0.1637 | 3 | 1 / 1 / 3 | 1.1501 | -1.1501 | 33.3% | 0.2883 | 0.1166 | -0.6238 to 0.1326 |

## Signal and trade economics

Quote-eligible markets include skipped entries. Net per quote is descriptive.

| Policy | Net per eligible quote | Mean winning trade | Mean losing trade |
|---|---:|---:|---:|
| prearmed/base | 0.0233 | 1.0281 | -1.2096 |
| prearmed/conservative | 0.0383 | 0.9637 | -1.0880 |
| experimental_risk/base | 0.0270 | 1.0861 | -0.5858 |
| experimental_risk/conservative | -0.0015 | 0.4979 | -0.9053 |
| loss_sized/base | 0.0060 | 1.2668 | — |
| loss_sized/conservative | -0.0151 | 0.7205 | -1.9476 |
| payoff/base | 0.0094 | 0.5217 | -1.1025 |
| payoff/conservative | -0.0039 | 0.3316 | -0.5751 |

## Coin attribution

| Policy | Coin | Trades | Wins | Losses | Net | Fees |
|---|---|---:|---:|---:|---:|---:|
| prearmed/base | BNB | 2 | 2 | 0 | 1.3203 | 0.2259 |
| prearmed/base | BTC | 3 | 1 | 2 | -2.2570 | 0.1974 |
| prearmed/base | DOGE | 2 | 2 | 0 | 1.2162 | 0.1698 |
| prearmed/base | HYPE | 5 | 5 | 0 | 7.1614 | 0.4624 |
| prearmed/base | SOL | 2 | 0 | 2 | -2.1215 | 0.0865 |
| prearmed/base | XRP | 4 | 3 | 1 | 1.6572 | 0.3922 |
| prearmed/base | ZEC | 2 | 0 | 2 | -2.0793 | 0.0838 |
| prearmed/conservative | BNB | 1 | 1 | 0 | 0.6231 | 0.1053 |
| prearmed/conservative | BTC | 3 | 1 | 2 | -1.9367 | 0.1603 |
| prearmed/conservative | DOGE | 5 | 3 | 2 | -0.8206 | 0.3992 |
| prearmed/conservative | HYPE | 4 | 4 | 0 | 5.9299 | 0.3283 |
| prearmed/conservative | SOL | 2 | 1 | 1 | 0.1423 | 0.1596 |
| prearmed/conservative | XRP | 4 | 4 | 0 | 4.1136 | 0.4484 |
| experimental_risk/base | BNB | 1 | 1 | 0 | 0.4694 | 0.1066 |
| experimental_risk/base | BTC | 2 | 1 | 1 | 0.4217 | 0.0939 |
| experimental_risk/base | DOGE | 3 | 2 | 1 | 0.7218 | 0.1917 |
| experimental_risk/base | ETH | 1 | 0 | 1 | -0.1349 | 0.0063 |
| experimental_risk/base | HYPE | 3 | 3 | 0 | 5.9122 | 0.2288 |
| experimental_risk/base | SOL | 1 | 0 | 1 | -0.9973 | 0.0411 |
| experimental_risk/base | XRP | 3 | 2 | 1 | 0.4419 | 0.2555 |
| experimental_risk/base | ZEC | 2 | 0 | 2 | -1.1605 | 0.0497 |
| experimental_risk/conservative | BNB | 1 | 0 | 1 | -0.8699 | 0.0339 |
| experimental_risk/conservative | BTC | 1 | 0 | 1 | -0.9406 | 0.0370 |
| experimental_risk/conservative | DOGE | 1 | 1 | 0 | 0.5209 | 0.0815 |
| experimental_risk/conservative | HYPE | 2 | 2 | 0 | 0.9727 | 0.1647 |
| loss_sized/base | DOGE | 1 | 1 | 0 | 1.2668 | 0.2021 |
| loss_sized/conservative | BNB | 1 | 1 | 0 | 0.7205 | 0.1635 |
| loss_sized/conservative | BTC | 1 | 0 | 1 | -1.9993 | 0.0787 |
| loss_sized/conservative | ETH | 1 | 0 | 1 | -1.8959 | 0.0738 |
| payoff/base | BTC | 4 | 3 | 1 | -0.0250 | 0.2435 |
| payoff/base | DOGE | 6 | 5 | 1 | 1.9937 | 0.5011 |
| payoff/conservative | BTC | 2 | 0 | 2 | -1.1501 | 0.0465 |
| payoff/conservative | DOGE | 1 | 1 | 0 | 0.3316 | 0.0700 |

## Chronological daily slices

These fixed-policy slices use the same continuous portfolio. They are descriptive and are not independently trained holdouts.

| Policy | UTC dates | Net | Closed |
|---|---|---:|---:|
| prearmed/base | 2026-08-21 to 2026-08-23 | 10.0280 | 16 |
| prearmed/base | 2026-08-24 to 2026-08-24 | -2.7835 | 2 |
| prearmed/base | 2026-08-25 to 2026-08-25 | -2.3470 | 2 |
| prearmed/conservative | 2026-08-21 to 2026-08-23 | 8.7265 | 14 |
| prearmed/conservative | 2026-08-24 to 2026-08-24 | -1.8086 | 4 |
| prearmed/conservative | 2026-08-25 to 2026-08-25 | 1.1338 | 1 |
| experimental_risk/base | 2026-08-21 to 2026-08-23 | 7.6171 | 12 |
| experimental_risk/base | 2026-08-24 to 2026-08-24 | -0.5994 | 2 |
| experimental_risk/base | 2026-08-25 to 2026-08-25 | -1.3435 | 2 |
| experimental_risk/conservative | 2026-08-21 to 2026-08-23 | -0.3169 | 5 |
| experimental_risk/conservative | 2026-08-24 to 2026-08-24 | 0.0000 | 0 |
| experimental_risk/conservative | 2026-08-25 to 2026-08-25 | 0.0000 | 0 |
| loss_sized/base | 2026-08-21 to 2026-08-23 | 1.2668 | 1 |
| loss_sized/base | 2026-08-24 to 2026-08-24 | 0.0000 | 0 |
| loss_sized/base | 2026-08-25 to 2026-08-25 | 0.0000 | 0 |
| loss_sized/conservative | 2026-08-21 to 2026-08-23 | -1.2789 | 2 |
| loss_sized/conservative | 2026-08-24 to 2026-08-24 | 0.0000 | 0 |
| loss_sized/conservative | 2026-08-25 to 2026-08-25 | -1.8959 | 1 |
| payoff/base | 2026-08-21 to 2026-08-23 | 4.1736 | 8 |
| payoff/base | 2026-08-24 to 2026-08-24 | -2.2049 | 2 |
| payoff/base | 2026-08-25 to 2026-08-25 | 0.0000 | 0 |
| payoff/conservative | 2026-08-21 to 2026-08-23 | -0.8186 | 3 |
| payoff/conservative | 2026-08-24 to 2026-08-24 | 0.0000 | 0 |
| payoff/conservative | 2026-08-25 to 2026-08-25 | 0.0000 | 0 |

Cost-basis drawdown excludes liquidation marks. Fees cover closed trades. Profit factor is undefined when there are no losses. Bootstrap intervals are descriptive and unreliable with few days and correlated markets. Payoff results before the artifact cutoff are retrospective.

Historical evidence cannot establish live fills or support $2/day. See the research checkpoint for data provenance and assumptions.

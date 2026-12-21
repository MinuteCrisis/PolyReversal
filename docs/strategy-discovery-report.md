# Strategy discovery report

## Decision

Abandon the original sequential reversal policy for new entries. Preserve its ledger and use it as a benchmark. No strategy has demonstrated a statistically defensible, cost-adjusted independent advantage. Continue the frozen payoff gate as paper research only. The $2 daily target on $25 requires 8% per day and has no supporting evidence here.

## Evidence

| Family | Result | Decision |
|---|---|---|
| Original sequential reversal | Six forward paper losses, about -$4.974 from $25, no completed hedge | REJECTED |
| Prearmed hedge | Short PolyOrderBooks replay +$4.897 base and +$8.052 conservative, 20 and 19 closes | PROMISING BUT UNVALIDATED |
| Conditional payoff gate | Four reused chronological folds +$1.066 base from 2 trades, +$0.596 conservative from 1 | PROMISING BUT UNVALIDATED |
| TWAP diffusion probability | 61 paired forecasts, Brier 0.13667 versus midpoint 0.14036, log loss 0.40751 versus 0.41157 | PROMISING BUT UNVALIDATED |
| External momentum and reversal | 269 signals each, isolated net markouts -$45.47 and -$23.94 | REJECTED |
| Book imbalance | 229 signals, isolated net markouts -$32.65 | REJECTED |
| Complementary IOC | Two historical quote signals, -$0.322 base; conservative +$0.718 from one close. Zero live-recorded signals | INSUFFICIENT DATA |
| ADX trend gate | -$3.012 versus -$5.986 unfiltered on 43 isolated signals | REJECTED |
| Settlement-value hedge | -4.317 versus -2.059 for fixed hedge, summed per-share units | REJECTED |
| Cross-asset lead/lag | Test Brier 0.2195 versus 0.2046 for fixed cross features; lower net per eligible signal | REJECTED |
| No trade | $0 P&L and zero exposure | Benchmark |

All classifications refer to the tested implementation. No-trade is a deterministic benchmark. The machine-readable comparison includes unavailable fields as null and distinguishes isolated sums from portfolio results. All historical studies were already inspected or use reused data. The small fresh payoff shadow snapshot in the evidence is an early paper observation, and has no independent-day validation.

## Strongest evidence and economics

The prearmed policy has the strongest short historical portfolio result. A complete equal-size pair pays $1 per share at settlement. Buying both legs below $1 after fees can earn a spread. A sequential entry carries directional risk until the second leg fills. The positive historical result depended on HYPE. Removing it and rerunning produced -$1.463 base and -$0.954 conservative. The five covered settlement dates include partial dates. The broader archive replay closed only two trades and lost $0.840 base. These results do not establish persistent edge.

The payoff gate attempts to abstain when estimated net payoff is poor. Its small walk-forward gain came mostly from abstention. A retrospective artifact is not independent on the historical archive. The early forward report is too small to support promotion.

The TWAP model approximates the probability of a Chainlink-style terminal average using Binance spot. Its small score improvement is not proof of profitable execution. The 61 paired observations were selected for available reference and quote data. The prior isolated entry gate selected zero of 14 eligible signals. Compare executable asks, fees and latency before any claim of economic benefit.

## Strategy A

The fixed-time study compares the first book at five minutes after opening with a 30-second external return, then tests a delayed round trip. It uses a two-second entry delay and a 30-second holding interval, walking displayed depth with fees. Both directions lost in isolated markouts. It provides no proof of an executable lead. Binance exchange timestamps can precede local receipt, and the contracts specify Chainlink TWAP. Historical data lacks verified settlement-aligned ticks. See [lag evidence](phase2-evidence/lag-imbalance-phase2.json).

## Strategy B

The existing causal diffusion estimator was scored against the UP midpoint at 300 seconds remaining on the same markets. Ten-bin calibration, Brier and log loss are saved in [paired scores](phase2-evidence/probability-benchmark-phase2.json). The forecast uses only prices through the decision timestamp. The reconstructed opening and source are proxies. Midquotes are not executable. No realized portfolio profit is attributed to these scores.

## Strategy C

The IOC replay submits two independent simulated orders at quoted limits. It walks observed depth, charges fees per level, reserves a fee bound, applies 20% exposure, 40% cash reserve, two-position and 8% daily-loss controls, and holds unmatched shares to recorded resolution plus settlement delay. Missing execution stays reserved as censored. The conservative scenario uses five seconds and half depth. The two opportunities are insufficient. Both legs share a sampled book timestamp, and the model cannot establish actual execution or queue priority. See [historical](phase2-evidence/complement-ioc-historical-phase2.json) and [live](phase2-evidence/complement-ioc-phase2.json) evidence.

## Strategies D and E

The imbalance study uses top-three UP bid and ask sizes and a fixed 0.2 imbalance threshold. Aggressor identification and complete public prints are unavailable. Both momentum and reversal markouts are negative. These are isolated round trips and omit shared capital competition.

The original reversal requires a future cheap complement. The observed failure paths never reached the hedge limit. Earlier threshold, rebound, stopping, sequence, rank and barrier experiments already tested variations. The fixed payoff gate is the only additional policy selected for the new journal alongside the prearmed benchmark. It is frozen and remains paper-only. See [research inventory](phase2-research-inventory.md).

## Capital and execution

$25 can place some five-share orders at inception under the current limits. The ordinary 0.80 target and 0.05 fee bound require at least $20.625 of equity for the gross 20% cap to permit five shares. The prearmed scheduled 0.97 target requires $24.875. At $20.02593 the ordinary baseline permits only 4.85 shares and cannot continue at a five-share minimum. At $25 the prearmed cap permits 5.02 shares before other limits. [Sizing snapshot](phase2-sizing-snapshot.json) checks every bot variant using its current risk limits and configured target. It assumes a 0.05 fee rate and five-share minimum. Other gates, reserves, fees and market minimums can restrict trading further. Controller and allocation scales can reduce size.

The original ledger is preserved. No risk limit was weakened. The forward comparison uses fresh independent $25 portfolios and records policy decisions, execution events and closed trade details. Recorded book depth and simulated fees cannot establish actual fills. The data has gaps and the old reference source differs from settlement. The isolated lag markouts are not portfolio returns.

## Independent data needed

There are zero verified independent days for strategy selection in this audit. Collect fresh chronological blocks after freezing the policy. Inspect the 24-hour, 3-day, 7-day and 14-day checkpoints for operational health. Treat these as descriptive. Plan for at least 30 independent daily blocks, potentially substantially more if trades are sparse or correlated. Estimate the required sample from the variance of paired daily net differences using n approximately equal to (1.96 + 0.84)^2 times variance divided by the squared minimum worthwhile daily improvement. Correlation, multiple comparisons and missing coverage increase the requirement. No fixed duration guarantees evidence.

## Next action

Run the local forward journal and retain the frozen policy. Inspect coverage, per-signal net payoff, loss tails, capital lockouts and conservative execution before considering any new experiment. The journal is already initialized and a separate local Python worker was started during this handover. The supervisor can manage it on its next normal startup. See [forward evaluation guide](forward-evaluation-guide.md). No real orders or wallet access were used.

## Directional portfolio follow-up

The fixed directional paper portfolios use one signal at five minutes elapsed and hold fills to settlement. Each starts with $25, uses the existing 8% entry budget, 20% exposure, cash reserve and daily loss limits, and charges sampled taker fees. Orders use a one-cent limit buffer, a two-second delay and displayed IOC depth. The conservative scenario uses five seconds and half depth.

The probability portfolio required at least two cents of estimated edge after fees. It lost $4.816 base and $3.480 conservative on three and two closed trades. External momentum lost $5.412 base, external reversal $6.407, and imbalance $6.634. All four also lost under conservative execution. Most signals were blocked by minimum size or risk limits. The forecast score comparison used a separate 300-seconds-remaining decision. These portfolio results reuse the same exploratory data.

The prearmed paper shadow snapshot showed +$0.961 from four closed trades, versus -$1.191 for its control from two. The payoff shadow showed +$0.058 from two closes. Both samples are too small for a profitability claim. Their separate start times prevent direct comparison across reports. The new journal starts a common evaluation window.

See the [directional portfolio evidence](phase2-evidence/directional-portfolio-phase2.json) and [prearmed shadow snapshot](phase2-evidence/prearmed-hedge-shadow.json).

The separate [shadow sizing snapshot](phase2-shadow-sizing-snapshot.json) checks each saved shadow portfolio using its balance, controller scale and configured target. Most existing shadows are below the five-share bound at the snapshot. The fresh journal began with enough gross capacity for 5.02 shares. This check assumes a 0.05 fee rate and a five-share minimum. Other gates can still reject orders. Recheck locally with `python -B -m scripts.audit_shadow_sizing`.

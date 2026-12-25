# Paper trade outcome audit

Open `reports/trade-outcome-audit.md` for the daily review. It shows settled
paper P&L with one cause per trade, plus independent results by date and fill
assumption. The supervisor refreshes it alongside the full evidence.

## Frozen evaluation result

The frozen paper evaluation failed the zero-loss criterion. Baseline lost
$2.0644 across two closed trades. Payoff lost $0.5190 on one closed trade.
The portfolio replay reproduced all three records exactly. Recorded fill
prices, sizes and fees matched historical books. Polymarket's final payouts
matched the local labels.

The profitable complete-pair mechanism repeated under base assumptions on
December 25. ETH also completed a profitable pair under conservative fills.
HYPE flipped from a profitable base pair to a conservative unhedged loss.
The fresh interval contributed +$0.9881 base and −$0.0278 conservative
to Baseline across four independent signals. Polymarket confirmed the
metadata and payout for all four. One fresh interval establishes recurrence
of the pair mechanism, with limited evidence about its frequency and no
evidence of consistent loss-free portfolio returns.

The sell stop retained losses. The longer hedge window recovered the
matched DOGE loss but retained the ETH and XRP losses and worsened aggregate
Baseline P&L in the base comparison. The complementary entry replay found
no eligible quote in 105 market observations at the preset net-cost cap.
The audited evidence supports keeping all three alternatives out of the
frozen evaluation. The paper journals and original risk controls remain in
service.

The paper supervisor publishes `reports/trade-outcome-audit.json` on a 60-second cycle when the frozen payoff artifact is present. To generate the report separately while the supervisor is stopped, run `.\.runtime\python.exe -B -m polyreversal.trade_outcome_audit` from the project directory.

- Paper trades reconcile recorded quantities, fees, cash flows and payout. Loss reviews include observed hedge quotes when fill evidence and book history are available. Quote checks are limited to recorded observations.
- Diagnostic wins are replayed on the saved books. The report compares results with the conservative execution scenario for the same signal. This is an execution sensitivity check.
- Repeatability is tracked on later UTC days for the same frozen policy and outcome mechanism. Compare net results across all evaluated signals by day. A recurring win by itself does not establish a profitable rule. Review censored and pending signals separately, and check `paper_watermark` for stale input.
- The independent replay gives each signal fresh hypothetical capital. Its totals are separate from the realized paper portfolio P&L.

The December 21 snapshot contains three settled paper losses and no paper wins. The ETH, XRP and DOGE losses reconcile to unhedged inventory settling at zero after no qualifying opposite quote was observed. The diagnostic's saved-book wins all came from one UTC day. Later-day repeatability was untested at this snapshot.

`forward_window_capture` measures elapsed full minutes and minutes with at least one recorded snapshot at each forward horizon. An elapsed horizon can contain substantial downtime. The presence of a snapshot only establishes that some market data was captured in that minute.

Run `.\.runtime\python.exe -B -m polyreversal.trade_outcome_audit --compare-sell-stop` for the matched sell-stop comparison. The candidate adds a $0.10 bid stop and uses the existing hedge timeout. The comparison runs on settled, complete-coverage independent signals with base and conservative execution. It writes `reports/forward-sell-stop-comparison.json`.

Run `.\.runtime\python.exe -B -m polyreversal.trade_outcome_audit --replay-ledger` for a fresh replay of the two frozen portfolios from their original start to the saved journal watermark. The command opens both original databases read-only, gives each model its original shared portfolio capital, and compares every closed record in a temporary journal. It writes `reports/frozen-ledger-replay.json`. This checks reproducibility from saved books, including fees, order timing and position accounting.

## Data validation and loss remedies

Run `.\.runtime\python.exe -B -m polyreversal.forward_data_audit --check-remote`. The local checks inspect snapshot identity, valid book levels, crossed quotes, coverage, settlement metadata and recorded paper fills. The optional Gamma check separately compares the final payout labels for all settled paper markets. The report is `reports/forward-data-audit.json`.

The first audit checked 20,784 rows in 65 evaluated signal windows. Thirteen other signals were censored. All three losing paper fills matched their saved levels and fees, and their final payout labels agreed with Gamma. Binance spot was present as a reference feature in 18,030 rows and reference inputs were missing in 2,754. The three loss markets settle using Chainlink 60-second TWAP. The Binance feature is a proxy for that reference and merits a separate comparison. [Polymarket market details](https://docs.polymarket.com/market-data/market-details)

ETH and XRP DOWN and DOGE UP all became unhedged positions. A complete pair is backed by collateral, but Polymarket accepts or rejects each order in a batch independently. The scoped complementary IOC replay inspected 105 markets and found zero qualifying entry quotes at its $0.99 all-in ceiling. The sell-stop test also retained losses. [Polymarket positions and tokens](https://docs.polymarket.com/concepts/positions-tokens) · [Polymarket order documentation](https://docs.polymarket.com/trading/place-orders) · [Ito et al., execution risk](https://www.nber.org/papers/w26706)

The trade audit shows base-only, conservative-only and shared closed signals to identify where simulation P&L changes as fills disappear. The censored-signal break-even number is a sensitivity calculation using the censored count. It carries no estimate of unobserved P&L.

Run `.\.runtime\python.exe -B -m polyreversal.forward_data_audit --reference-sensitivity` to remove reference prices in memory and replay both frozen strategies under both execution assumptions. Compare the decisions, trade records and execution events in `reports/forward-reference-sensitivity.json`. The frozen Payoff gate groups signals by asset, hedge gap and time remaining. This check tests the existing policy's dependence on the proxy. It does not construct missing Chainlink TWAP observations from spot data. [Polymarket reference feed documentation](https://docs.polymarket.com/market-data/realtime-data)

The remote data audit also checks all evaluated diagnostic markets. It compares the condition ID, labeled final payout, UP and DOWN token mappings, and contract end time as documented by Gamma. Unknown and mismatched results are reported separately. It reads public market metadata and leaves the journals untouched.

Run `.\.runtime\python.exe -B -m polyreversal.trade_outcome_audit --compare-until-expiry` for a fixed comparison that extends only the hedge window to market expiry on 15-minute markets. The output `reports/forward-hedge-until-expiry.json` includes each matched loss, the candidate's fills and daily results. The first comparison was retrospective on the audited sample. Use subsequent untouched dates for repeatability.

For the first 65 evaluated signals, the longer window changed the DOGE Payoff loss from -$0.5190 to +$0.2424 in the base replay. The reproduced ETH and XRP Baseline losses were unchanged. In aggregate, base Payoff remained negative and base Baseline's result worsened. The alternative still had losses under conservative execution.

## First fresh interval

Four signals evaluated on December 25 had complete snapshot coverage, with a maximum gap of 2.413 seconds. All came from the same 15-minute interval. Frozen Baseline produced +$0.9881 under base fills and -$0.0278 under conservative fills. Payoff closed no simulated trades. Extending the hedge deadline did not change those results.

HYPE is the new conservative loss. The displayed opposite ask was $0.78 at both attempts, with 30 shares there against the modeled 5.12-share order. The $0.01 slippage assumption raised its execution price to $0.79 above a $0.78685 hedge limit. Three-second latency with half depth and no slippage produced +$0.2400. Adding one cent with either half or full depth produced -$0.9292. That sensitivity isolates the modeled slippage in this case. A higher price limit changes the fee-adjusted payout margin and needs prospective testing. Exchange orders are evaluated independently. [Polymarket order documentation](https://docs.polymarket.com/trading/place-orders)

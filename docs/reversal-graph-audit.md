# Reversal graph audit

The strategy buys UP and DOWN at different times in the same market. Equal shares form a complete pair worth $1 per share before costs. The example in the [shared development plan](https://chatgpt.com/share/6b27d893-1538-83ee-aaf7-07e12203637) buys UP at $0.20 and later DOWN at $0.20. The $2 daily target on $25 is a research target.

The graph audit checks both directions of a sequential token-price swing. It also records crossings of the reference opening price as context. A crossing alone does not establish a profitable pair. The reference currently may be Binance spot, which can differ from the settlement oracle.

The audit records the best observed quoted pair, a latency and displayed-depth candidate including fees, the configured entry and hedge restrictions, baseline execution events, and payoff-gate events. These are hindsight diagnostics. They cannot establish that a trader could have known the future swing or secured both fills.

Run `python -m polyreversal.reversal_graph_audit --hours 1 --output reports/reversal-graph-audit.json` for historical analysis. The recurring `payoff_forward_audit` also includes desirable graphs and portfolio position status in `reports/payoff-forward-audit.json`.

## Retry experiment

The baseline marks a market seen even when its first order fails to fill. `retry_entry_research.py` tests one delayed retry after an unfilled or expired entry. It rechecks the current price and risk limits. No live policy was changed.

The two-hour base replay returned +$1.89 for the baseline and +$4.03 for a two-second retry. The 12-hour base replay returned -$2.92 and -$5.78 respectively. Under conservative execution the 12-hour values were -$3.34 and -$3.74. Totals sum independent $25 blocks. The wider study does not support promotion.

Run `python -m polyreversal.retry_entry_study --hours 12 --as-of 1797773658.4604971 --output reports/retry-entry-study-12h.json` to reproduce. Sampled books, assumed fills, and complete-path selection limit the evidence.

# PolyReversal project goal

Develop and validate a local paper trading strategy for 15-minute Polymarket crypto Up/Down markets. Start with $25 and investigate a $2 daily net profit target. Returns remain unproven.

The strategy seeks a cheap first outcome, then the complementary outcome after a reversal in the same market. Equal quantities can be merged or redeemed for $1 per complete pair before costs. Include fees, liquidity, latency, capital constraints and losses on incomplete pairs. The example price path and opening-price crossings guide analysis without requiring every profitable swing to cross the opening price.

Verify each stage independently after simulation.

1. Validate timestamps, books and settlement references.
2. Inspect the observed graph for sequential swings and estimate executable pair costs.
3. Explain missed entries and hedges using recorded events and price limits.
4. Reconcile positions, cash and net P&L.
5. Test proposed changes on chronological data and fresh paper observations before promotion.

The [shared development plan](https://chatgpt.com/share/6b27d893-1538-83ec-af23-b07e12203637) supplies the original strategy. The current graph audit is described in [reversal-graph-audit.md](reversal-graph-audit.md). Live financial orders require a separate decision and are outside the current paper tests.

# External repository review

Reviewed source files on 20 December 2026. These projects provide engineering ideas. Their reported returns have not been independently verified.

| Repository | Relevant material | Application |
|---|---|---|
| [fzheng/polybot](https://github.com/fzheng/polybot) | Two-leg strategy and paper accounting in `src/strategy/auto.rs` and `src/paper/mod.rs` | Consider partial hedge imbalance and explicit cycle accounting. Its target relaxation needs a fee-aware test. |
| [jabrahamtech/oraclebook](https://github.com/jabrahamtech/oraclebook) | `oraclebook/core/depth_paper_executor.py` and depth executor tests | Adopted conservative simulated depth consumption across snapshots. Our implementation was written independently. |
| [sethigeet/polybench](https://github.com/sethigeet/polybench) | `strategies/hedging.py` tracks inventory and volatility | Useful for future quote controls. Its market-making approach differs from our sequential reversal strategy. |
| [coletriebold/Prediction-Market-Arbitrage](https://github.com/coletriebold/Prediction-Market-Arbitrage) | Paper trading lab and venue comparisons in the README | Useful reference for separating research from execution. Cross-venue opportunities require matching settlement rules. |

These four repositories list MIT licenses. No source code was copied. Review the relevant licenses and attribution obligations before incorporating external code.

The [Timmzh cross-asset bot](https://github.com/Timmzh/polymarket-arb-btc_eth) discusses BTC/ETH pairs. Opposite outcomes across different assets can both lose. PolyReversal continues to pair outcomes within the same market.


# Accelerated historical validation

## Conclusion

**C. Historical evidence remains insufficient.** The PolyOrderbooks-only
prearmed simulation earned $4.90 from $25 in the base case and $8.05 under
the specified conservative scenario. These are different sets of simulated
trades over four observed UTC dates. They do not establish an independent
edge or support $2 per calendar day. The newly acquired verified BBO
development sample lost money. No real orders or wallet connections were used.

## Portfolio evidence

[PolyOrderbooks comparison](historical-validation-report.md) contains
continuous $25 balances, fees, daily outcomes, drawdown, profit factor,
hedge rates, coin attribution and descriptive block intervals. The market
range was August 21–24, 2026, with 265 markets, 109,273 snapshots and 210
entry-threshold eligible markets. Daily totals span five UTC dates including
delayed settlements. The frozen payoff artifact was trained later than
these dates, so its replay is retrospective.

[Combined replay](historical-combined-results.md) includes 2,679 markets,
523,038 snapshots and 18 observed UTC dates from June 15 to August 24.
It contains long gaps. The frozen baseline in the original combined run
ended at $24.16 after two trades. Its equity-scaled gross-pair sizing can
fall below the five-share minimum after a loss and block later entries.
The importer assigned a 24-hour label delay to Gensx and PolyOrderbooks.
This is a conservative assumption and affects capital availability. The
separate loss-sized experiment changes only the exposure sizing basis,
retains worst-case and cash checks, and ended at $25.41 base and $16.13
conservative. It was rejected for promotion. The 72-day elapsed-calendar
mean includes days without observations and is not an estimate of daily
opportunity. Observed days can also be incomplete.

[Aliplayer development replay](historical-aliplayer-results.md) used only
fresh, positive-size BBO quotes with source times no later than receipt.
Gamma independently verified the sampled token mappings and outcomes.
Of 97 metadata markets, only three had paired snapshots within their
market windows. Base prearmed ended at $24.48 and conservative at $23.48.
The assumed fee was 0.05 and minimum order size five shares. No deeper
levels were invented. Source clock anomalies, zero sizes and absent
quotes remove most records.

## Reversal and execution audit

[Reversal study](../polyreversal/historical_reversal_stats.py) found 247
first-cheap signals on PolyOrderbooks. Of these, 147 were censored by
gaps, 30 had no delayed entry fill, 57 had no pair quote and 13 had a
delayed depth-supported pair quote. Mean conditional candidate profit was
$3.39 for five shares, with a 425-second mean delay. These are isolated
quote proxies. They exclude portfolio competition and do not prove fills.

The [candidate audit](../polyreversal/historical_candidate_audit.py)
replayed the 13 desirable graphs with isolated capital. Three had no
observed hedge fill under the prearmed rule. Two of those settled profitably
and one lost about $0.73. A missed hedge can therefore coincide with either
a win or a loss. These isolated results cannot be added to the continuous
portfolio as missed profit. The execution audit is available in each
candidate's event and attribution fields. Portfolio-level counterfactual
missed profit remains uncertain.

## Public data and fidelity

- Obadiaha declares MIT. The [dataset card](https://huggingface.co/datasets/obadiaha/polymarket-crypto-5m-15m)
  covers multiple data types. The March 6 book sample contained 304,067
  rows, including 124,311 15-minute rows. Median per-token spacing was
  10.0 seconds and p95 13.3 seconds. Ten-level-shaped data alone does not
  verify token-to-outcome mapping or one-second fillability. Available
  sampled partitions do not establish 90–180 complete days.
- [Aliplayer](https://huggingface.co/datasets/aliplayer1/polymarket-crypto-updown)
  declares MIT. A pinned BTC 15-minute shard supplied 193,961 BBO rows.
  The source had unknown historical fees, zero sizes and clock anomalies.
  The adapter rejects stale or future source timestamps and requires both
  observed sides. Its output is top-of-book only. A later shard remains
  unexamined for strategy evaluation.
- [OpenMarket](https://huggingface.co/datasets/gregyoung14/openmarket-btc-polymarket)
  supplied 34 checksum-verified files over 30 partition dates, February 12
  through March 18. These are BTC quote updates, without full depth.
  Partition dates do not imply complete 24-hour market coverage.
- The local Gensx archive is top-of-book. PolyOrderbooks contains multiple
  displayed levels, and Marketlens uses reconstructed books with mirrored
  complementary liquidity. The mirrored Kresmion archive is excluded from
  execution evaluation. Review the importers and upstream terms before
  redistributing data. No raw datasets are included in the repository.

## Reserved quote-only test

The fixed OpenMarket quote-persistence study used a first ask at or below
$0.20, a 15-second freshness limit, 1/3/10-second horizons and an assumed
0.05 fee rate. Development used 16 partition dates, validation nine and
the reserved test five. The test had 354 signals, 299 surviving entry
quotes at one second and no affordable pair quotes at any horizon.
The validation set had one affordable quote at ten seconds from 435
signals. All observed opposite-quote ages were in the 0–1-second bucket,
so the age comparison could not be established. No strategy was tuned
on the test. Quote persistence is a proxy, with no depth, queue, outcome
or realized P&L evidence.

## Independent review and risk

DeepSeek DeepThink
challenged the denominator, incomplete paths, fee assumptions and queue
risk. The candidate audit and quote study support the need to separate
signal, entry and hedge outcomes. The review's statements about actual
fills and venue-specific settlement require independent evidence. A
causal wait-for-price rule can be evaluated without look-ahead if all
first-leg outcomes are included. Randomized live orders were not performed.

The daily risk guard and loss-sized variant remain research-only.
The guard caps projected worst-case loss in the simulator and reserves
cash for the hedge. Risk bounds depend on modeled fills and settlement.
The loss-sized variant did not survive conservative stress. The frozen
policies and forward data remain unchanged.

## Limitations and next research

No untouched full-depth, outcome-verified 30–90-day execution holdout
was established. Historical fees are assumed where unknown. Neither
books nor the quote-only holdout establish real fills, queue priority,
actual slippage or settlement timing. Drawdown is cost-basis drawdown,
which can understate liquidation losses. Bootstrap intervals use very
few observed days and correlated markets. The reported continuous
portfolios include losing trades and zero-trade dates.

Next, acquire legally accessible event-level books with verified token
mapping, sequence timestamps, trade prints and historical fee schedules.
Pre-register a single causal hypothesis and evaluate on a separate
chronological period. Test every attempted entry through resolution,
including missing data and unhedged positions. Keep the frozen forward
policies unchanged.

## Reproduction

See [the research checkpoint](research-checkpoint.md) for the one-command
paper startup, resumable campaign, dataset import and quote-study commands.
The regression suite and focused tests cover the risk guard, adapter,
checkpoint recovery, health and reporting.

## Walk-forward and verification

Purged payoff walk-forward was attempted on PolyOrderbooks and Gensx.
Neither produced an eligible fold with the predeclared split sizes.
PolyOrderbooks had 82 calibration records across 71 intervals. The
24-hour assumed label delay further restricts usable training labels.
No zero-fold total is interpreted as a return. Existing historical
walk-forward studies remain available under reports.

The full regression suite passed 419 tests. All reported continuous
portfolios reconciled ending equity to starting capital plus realized
P&L, with no open positions remaining. The paper supervisor and shadow
watermarks were healthy at the final check. The PTB observer remains
subject to its earlier HTTP 403 block.

## Import and quote study commands

The following commands use already downloaded local files.

~~~powershell
.\.runtime\python.exe -B -m scripts.adapt_aliplayer_bbo data/research-public/aliplayer/btc15-development.sqlite --output data/research-public/aliplayer/btc15-new.sqlite --fee-rate 0.05
.\.runtime\python.exe -B -m polyreversal.continuous_history --db data/research-public/aliplayer/btc15-new.sqlite --policies prearmed --scenarios base conservative --output reports/aliplayer-new.json
.\.runtime\python.exe -B scripts/analyze_openmarket_quotes.py --stop-date 2026-03-02 --output reports/openmarket-quote-development.json
.\.runtime\python.exe -B scripts/analyze_openmarket_quotes.py --start-date 2026-03-02 --stop-date 2026-03-11 --output reports/openmarket-quote-validation.json
.\.runtime\python.exe -B scripts/analyze_openmarket_quotes.py --start-date 2026-03-11 --output reports/openmarket-quote-holdout.json
~~~

The pinned Aliplayer BTC shard SHA256 is
`7908104698227d880f850eff25384fa65d3a72661cb5c6200f266352137b954d`.
The markets file SHA256 is
`2cf01fea1659cc96193f2437e8b95a05429ad6bede359fe5d0193974c154219f`.
The [Marketlens repository](https://github.com/marketlenstrade/polymarket-historical-data)
declares CC BY 4.0 and MIT for its repository. Gensx data redistribution
terms were not independently established. PolyOrderbooks cites its
[research release](https://doi.org/10.5281/zenodo.22084114).
Verify upstream terms before publishing any raw data.

# Local paper bot

The bot discovers current 15-minute markets, streams public books, simulates fills and maintains independent portfolios. It persists checkpoints and transition records in SQLite. It never submits orders or requires a wallet.

## Supervised local operation

From the project directory, run the collector, paper portfolios and dashboard
under one foreground supervisor.

```powershell
python -m polyreversal.supervisor --db data/predictor-live.sqlite --port 8765 --sequence data/frozen-sequence-v1.json
```

The supervisor restarts failed children with backoff and writes logs to
`reports/supervisor`. Press Ctrl+C to stop its owned services gracefully.
It also checks the collector and bot heartbeats after a 180-second startup
grace period. Two consecutive expired checks restart the affected owned child
with backoff. Stop requests take precedence. An unavailable state database
does not trigger a heartbeat restart. Fresh feed data is monitored separately.
These checks apply when running the supervisor from the updated source.
It refuses to start if the database has a fresh running collector or bot.
The supervisor runs paper policies only. A computer that sleeps or loses
network access will have data gaps. Collection has no disk-space cutoff.

The collector defaults to Binance spot as a supplemental proxy. To collect
the contract-aligned Chainlink 60-second TWAP through PolyBolt, configure
the environment variables described in [PolyBolt notes](polybolt.md) and use
`--reference both` with the supervisor or collector. Credentials are
required. Opening observations may still differ from the exact settlement
sample, so check the contract rules and final payouts.

The current separately started local services can continue running without
the supervisor. Stop them using their normal stop controls before switching
to supervised operation. The dashboard stop button stops the paper bot and
therefore also ends a supervised run.

The supervisor also runs a read-only research cycle every 1,800 seconds.
Its report is written to `reports/supervisor/research-cycle.json`, with
summaries appended to a JSONL history. It audits first eligible signals,
including unfilled entries, and excludes incomplete paths. A causal
return estimate uses only previously available outcomes. Research
results never change the running trading policies.

For a standalone cycle, run
`python -m polyreversal.research_cycle --interval 1800`.
Omit `--interval` to run once.

```powershell
python -m pip install -e .
python -m polyreversal.bot --config config.example.json
```

Use `--db data/another-run.sqlite` for an independent run. Use `--reference binance` for supplemental spot data or `--reference chainlink` with the documented credentials. Verify the reference against each contract's settlement rules.

Inspect and stop the run with the same database path.

```powershell
python -m polyreversal.bot --status
python -m polyreversal.bot --stop
python -m polyreversal.bot --resume
```

The default database is `data/bot-paper.sqlite`. Restarting with the same configuration resumes persisted positions. A changed configuration requires a new database. To use an existing public collector, pass its database with `--external-feed`. A stale feed prevents new simulated entries because no new books are available.

For the local dashboard, run `python -m polyreversal --db data/bot-paper.sqlite serve`. It binds to loopback. The scanner score is a heuristic. The dashboard stop control stops the paper bot.

## P&L research

```powershell
python -m polyreversal.pnl_optimizer --db data/bot-paper.sqlite --output reports/pnl-optimization.json
python -m polyreversal.pnl_report
```

The optimizer compares 48 entry, pair-target, wait and exit configurations using a chronological split. It requires positive validation P&L and improved drawdown-adjusted utility before selecting an alternative. It never changes the running bot configuration. The final test block is reported separately. Repeated tuning on that block invalidates its holdout role.

The P&L report uses the frozen research artifacts and the recorded public feed in `data/predictor-live.sqlite`. Each policy starts with $25 at the same forward boundary. Open positions are carried at acquisition cost. The local scheduled report can run only while the device and collector are available.

Use `--research-shadows` on the paper bot to compare heuristic score gates,
sell and hedge exits, and a realized-return gate. These are independent
simulated portfolios. They do not submit orders or establish a profitable edge.

## Release status

Paper execution, local collection, risk controls, reporting and research are available. Real order submission, wallet custody and on-chain merging are not implemented. The original release plan requires positive out-of-sample evidence, at least 30 days of paper validation and operator eligibility checks before production integration. The current research has not established a profitable edge or the $2 daily target.
# Supervising paper shadows

The local supervisor starts the collector, paper bot, dashboard, research
cycle and three paper shadow workers. It restarts failed workers and
workers whose report watermark remains stale after the startup grace period.
Shadow state is retained in separate SQLite files under the data directory.

Run the supervisor with

```powershell
python -m polyreversal.supervisor --db data/predictor-live.sqlite --port 8765 --sequence data/frozen-sequence-v1.json
```

The supervisor refuses to start while the collector or bot is already
active. Stop existing standalone workers before starting a supervised
session using the same database. The dashboard stop control requests
shutdown of the supervised paper services.

## Collector process lock

The collector holds a database-specific operating-system lock for its lifetime.
A second upgraded collector cannot take over merely because the first one's
heartbeat is stale. Stop the original process before restarting a hung collector.
The existing heartbeat lease remains useful for detecting older collectors
that do not yet hold the process lock. The lock file may remain on disk after
exit and should not be deleted to bypass a running process.

## Order price increments

New collector versions preserve each side's tick size when the exchange
supplies it, including market-stream tick changes. Missing values remain
unknown. The standalone `order_grid.limit_order` helper rounds hypothetical
buy prices down, sell prices up and share quantities down to two decimals.
It rejects orders below the supplied minimum.

Existing frozen paper policies do not use this helper. Tick metadata will
be available in new snapshots after the collector is restarted with this
version. Historical snapshots without tick metadata cannot establish order
grid compliance. The live public discovery check failed with a remote
connection reset during verification.

The `order_grid.quote_limit` helper evaluates a hypothetical limit order
against displayed depth using the supplied tick, minimum share size and
taker fee rate. It reports partial fills and charges fees per price level.
It does not establish queue priority or reserve liquidity across orders.
The frozen paper policy continues to use its original execution model.
## Current local operation

The paper collector, bot, dashboard, research cycle and four shadow workers
are now owned by the local supervisor. The dashboard is at
http://127.0.0.1:8766. The supervisor uses the existing
`data/predictor-live.sqlite` and shadow databases.

After migrating the standalone services, the bot start timestamp and all
four shadow signatures were preserved. Both heartbeats, snapshot writes,
shadow watermarks and the dashboard were verified after restart.

The supervisor runs only while the computer and its process are available.
Use the dashboard stop control to stop the supervised paper run. Restart
with the supervisor command above, using port 8766 if that port is desired.

# BTC and ETH archive research

The [recorded-book archive](https://github.com/gensx-x1/polymarket-btc-eth-updown-data) was imported at revision `869052227ffa4a07413c2295425dc852c10cce8b`. It provides top-of-book prices and sizes. Resolved outcomes are checked through Polymarket Gamma. The importer assumes a 0.05 fee rate and delays label availability by 24 hours. Raw files remain local.

```powershell
python -m pip install zstandard scikit-learn
python -m polyreversal.import_gensx --download --db data/historical-gensx.sqlite
python -m polyreversal.dataset_quality --db data/historical-gensx.sqlite --output reports/gensx-quality.json
python -m polyreversal.sequential_research --db data/historical-gensx.sqlite --cache data/sequence-gensx-new.jsonl --output reports/gensx-build.json --max-gap 60 --execution-max-age 15 --stride 60 --build-only
python -m polyreversal.tree_research --cache data/sequence-gensx-new.jsonl --output reports/tree-new.json
```

Of 2,318 resolved markets with books, 1,891 had a qualifying 0.20 entry quote. Only 143 had a complete post-signal path within a 15-second maximum gap. A 60-second gap includes 1,123. Larger gaps weaken fill inference and can hide price movement.

The 0.30/0.90 rule increased simulated pair completion in the archive, but reduced total simulated P&L in the fixed-rule comparison. The nonlinear model comparison selected no policy for promotion. The archive is exploratory and has been reused during research. Fresh forward data remains necessary.

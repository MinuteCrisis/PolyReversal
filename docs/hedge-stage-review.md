# Hedge-stage exit sensitivity

```powershell
.\.runtime\python.exe -m polyreversal.hedge_path_audit --output reports/hedge-path-prearmed.json
.\.runtime\python.exe -m polyreversal.hedge_exit_counterfactual --output reports/hedge-exit-base.json
.\.runtime\python.exe -m polyreversal.hedge_exit_counterfactual --depth .5 --slippage .01 --output reports/hedge-exit-stress.json
```

The hedge path audit measures observed full-depth pair costs before the first
recorded hedge. It uses the scheduled target and reports gaps in book coverage.
It does not establish executable fills or predict future prices.

The HYPE loss had no observed target crossing. Its best displayed full-depth
pair cost was 1.013139 per share, above the $1 payout. Three other trades
completed pairs. The observations are too few to infer a reliable entry rule.

The exit sensitivity compares hypothetical sales with each recorded trade's
baseline P&L. It tests time exits and bid stops on the same common trades. It
assumes pending hedges can be cancelled immediately, and excludes capital
reuse and queue effects. Missing execution observations are censored.

On four trades, baseline P&L was +$0.96. A 120-second exit produced +$1.13
under base assumptions and +$0.82 with a 50% depth haircut and 1-cent slippage.
All tested exits underperformed the baseline under that stress. No policy was
promoted. These isolated counterfactuals do not simulate a new $25 portfolio.

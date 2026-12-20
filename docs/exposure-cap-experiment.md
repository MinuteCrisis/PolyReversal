# Exposure-cap portfolio experiment

The fixed portfolio evaluator supports `single_position` and
`smaller_exposure` presets. Both use the existing simulator and $25 initial
equity. The smaller preset also reduces initial and total exposure fractions
and the realized daily-loss threshold. It does not enforce a hard daily
worst-case loss limit.

Gensx late block, base execution, yielded -$4.318 for baseline and +$3.864
for one position. Under conservative execution the corresponding results were
-$3.930 and -$0.115. Earlier blocks were mixed. PolyOrderbooks late block
yielded -$1.760 and -$1.189 under base execution, and -$1.823 and -$0.633
under conservative execution. The smaller preset produced no fills on Gensx.

These are exploratory blocks with independent $25 starts. Position limits can
change which later trades are admitted. No preset is promoted to the frozen
forward strategy.

Run `python -m polyreversal.fixed_portfolio_eval --db data/historical-gensx.sqlite --output reports/gensx-risk-cap.json --presets baseline single_position smaller_exposure --stresses base conservative --fee-scenario current_category`.

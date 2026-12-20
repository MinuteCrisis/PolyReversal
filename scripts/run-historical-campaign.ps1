param([switch]$Resume)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root '.runtime/python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $python = (Resolve-Path (Join-Path $root '.venv/Scripts/python.exe')).Path
}
Set-Location -LiteralPath $root
New-Item -ItemType Directory -Force -Path 'reports', '.tmp' | Out-Null
$checkpoint = '.tmp/historical-campaign-v1.json'
$arguments = @('-B', '-m', 'polyreversal.continuous_history',
    '--policies', 'prearmed', 'experimental_risk', 'loss_sized', 'payoff',
    '--payoff-artifact', 'data/payoff-policy-v1.json',
    '--scenarios', 'base', 'conservative', '--checkpoint', $checkpoint,
    '--output', 'reports/continuous-campaign.json')
if ($Resume) { $arguments += '--resume' }
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw 'Continuous replay failed.' }
& $python -B -m polyreversal.historical_reversal_stats --db data/historical-polyorderbooks-15m.sqlite --output reports/historical-reversal-stats.json
if ($LASTEXITCODE -ne 0) { throw 'Reversal study failed.' }
& $python -B -m polyreversal.historical_candidate_audit
if ($LASTEXITCODE -ne 0) { throw 'Candidate audit failed.' }
& $python -B scripts/render_historical_report.py reports/continuous-campaign.json --output docs/historical-campaign-results.md
if ($LASTEXITCODE -ne 0) { throw 'Report rendering failed.' }

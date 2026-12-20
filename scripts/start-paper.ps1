param(
    [string]$Database = 'data/predictor-live.sqlite',
    [string]$Logs = 'reports/supervisor',
    [int]$Port = 8765,
    [ValidateSet('binance', 'chainlink', 'both', 'none')]
    [string]$Reference = 'binance',
    [double]$Duration = 0
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    $Python = Join-Path $ProjectRoot '.runtime/python.exe'
}
if (-not (Test-Path -LiteralPath $Python)) {
    throw 'Create the Python environment using the README setup instructions first.'
}
$Arguments = @('-B', '-m', 'polyreversal.supervisor', '--db', $Database,
               '--port', "$Port", '--reference', $Reference, '--logs', $Logs)
if ($Duration -gt 0) { $Arguments += @('--duration', "$Duration") }
Push-Location -LiteralPath $ProjectRoot
try {
    & $Python @Arguments
    $Result = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $Result

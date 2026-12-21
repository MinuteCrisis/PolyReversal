param([int]$DashboardPort = 8767)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$ReportPath = Join-Path $Root 'reports/feasibility-status.json'
$Now = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0
$Processes = Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python' -and $_.CommandLine }
$Checks = [ordered]@{}
foreach ($Item in @(
    @('CollectorProcess','polyreversal.predictor_data'),
    @('ForwardProcess','polyreversal.strategy_forward'),
    @('MonitorProcess','polyreversal.feasibility_monitor')
)) {
    $MatchesFound = @($Processes | Where-Object { $_.CommandLine.Contains($Item[1]) })
    $Checks[$Item[0]] = ($MatchesFound.Count -gt 0)
}
try {
    $Report = Get-Content -LiteralPath $ReportPath -Raw | ConvertFrom-Json
    $Checks['MonitorFresh'] = (($Now - $Report.watermark) -ge 0 -and ($Now - $Report.watermark) -le 180)
    $Checks['ForwardFresh'] = ($Report.worker_update_age_seconds -le 180 -and ($Now - $Report.watermark) -le 180)
    $Python = Join-Path $Root '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $Python)) { $Python = Join-Path $Root '.runtime/python.exe' }
    $Live = & $Python -B (Join-Path $Root 'polyreversal/health.py') --db (Join-Path $Root 'data/predictor-live.sqlite') | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw 'Live database probe failed' }
    $Checks['CollectorHeartbeatFresh'] = ($null -ne $Live.collector_age -and $Live.collector_age -ge 0 -and $Live.collector_age -le 90 -and $Live.collector_status -eq 'running')
    $Checks['MarketDataFresh'] = ($null -ne $Live.market_age -and $Live.market_age -ge 0 -and $Live.market_age -le 30)
    $Report.portfolios.PSObject.Properties | ForEach-Object {
        Write-Output ('{0}: {1}; balance ${2:N4}; max {3} shares; {4}' -f
            $_.Name, $_.Value.trading_status, $_.Value.current_balance,
            $_.Value.max_allowed_order_shares, ($_.Value.blocking_reasons -join ', '))
    }
    Write-Output ("Market data age {0:N1}s; estimated forward update age {1:N1}s" -f
        $Live.market_age, ($Report.worker_update_age_seconds + $Now - $Report.watermark))
} catch {
    $Checks['MonitorFresh'] = $false
    Write-Output "Monitor report unavailable: $($_.Exception.Message)"
}
try {
    $Dashboard = Invoke-RestMethod -Uri "http://127.0.0.1:$DashboardPort/api/status" -TimeoutSec 5
    $Checks['DashboardAvailable'] = ($null -ne $Dashboard.feasibility)
} catch {
    $Checks['DashboardAvailable'] = $false
}
$Checks.GetEnumerator() | ForEach-Object { Write-Output ("{0}: {1}" -f $_.Key, $_.Value) }
if ($Checks.Values -contains $false) { exit 1 }
exit 0

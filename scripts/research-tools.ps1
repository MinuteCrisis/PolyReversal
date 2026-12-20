param(
    [ValidateSet("Status","Pnl","Test","SerialTest","Audit","Fees","Stress","Indicators","Trend","All")]
    [string]$Action = "Status"
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".runtime\python.exe"
if (!(Test-Path $python)) { throw "Local Python runtime missing" }
Push-Location $root
try {
    function Invoke-ResearchPython {
        param([string[]]$Arguments)
        & $python @Arguments
        if ($LASTEXITCODE -ne 0) { throw "Python command failed with exit code $LASTEXITCODE" }
    }
    if ($Action -in @("Status","All")) {
        Invoke-ResearchPython @("-m","polyreversal.readiness")
    }
    if ($Action -in @("Pnl","All")) {
        Invoke-ResearchPython @("-m","polyreversal.pnl_report","--output","reports/latest-pnl-25.json") | Out-Null
        $report = Get-Content "reports/latest-pnl-25.json" -Raw | ConvertFrom-Json
        "Bot data as of $([DateTimeOffset]::FromUnixTimeSeconds([long]$report.as_of).ToString('u'))"
        foreach ($item in $report.models.PSObject.Properties) {
            $model = $item.Value
            $b = $model.pnl_breakdown
            '{0}: equity=${1:F2} net=${2:F2} wins={3} losses={4} realized=${5:F2} open={6}' -f $item.Name,$model.equity_at_cost,$model.net_pnl,$b.winning_trades,$b.losing_trades,$b.realized_pnl,$model.open_positions
        }
        foreach ($key in @("daily_budget_shadow","adaptive_hedge_shadow","prearmed_hedge_shadow","prearmed_budget_shadow","prearmed_sell_stop_shadow")) {
            $shadow = $report.$key
            if (!$shadow) { continue }
            "Shadow $key as of $([DateTimeOffset]::FromUnixTimeSeconds([long]$shadow.watermark).ToString('u'))"
            foreach ($item in $shadow.attribution.models.PSObject.Properties) {
                $b = $item.Value
                '{0}: net=${1:F2} realized=${2:F2} wins={3} losses={4} open={5}' -f $item.Name,$b.equity_change_at_cost,$b.realized_pnl,$b.winning_trades,$b.losing_trades,$b.open_positions
            }
        }
    }
    if ($Action -in @("Test","All")) {
        Invoke-ResearchPython @("-m","polyreversal.parallel_tests","--workers","4")
    }
    if ($Action -eq "SerialTest") {
        Invoke-ResearchPython @("-m","unittest","discover","-s","tests","-q")
    }
    if ($Action -in @("Audit","All")) {
        Invoke-ResearchPython @("-m","polyreversal.shadow_loss_audit","--state","data/prearmed-hedge-shadow.sqlite","--output","reports/prearmed-loss-postmortems.json")
        Invoke-ResearchPython @("-m","polyreversal.shadow_loss_audit","--state","data/prearmed-sell-stop-shadow.sqlite","--output","reports/prearmed-sell-stop-loss-postmortems.json")
        Invoke-ResearchPython @("-m","polyreversal.shadow_fill_audit")
        Invoke-ResearchPython @("-m","polyreversal.shared_depth_audit")
        Invoke-ResearchPython @("-m","polyreversal.sizing_audit")
        Invoke-ResearchPython @("-m","polyreversal.hedge_latency_audit")
    }
    if ($Action -in @("Stress","All")) {
        Invoke-ResearchPython @("-m","polyreversal.shadow_stress")
        Invoke-ResearchPython @("-m","polyreversal.shadow_stress","--candidate","prearmed_budget")
        Invoke-ResearchPython @("-m","polyreversal.shadow_stress","--candidate","prearmed_sell_stop")
    }
    if ($Action -in @("Fees","All")) {
        foreach ($state in @("prearmed-hedge-shadow","prearmed-budget-shadow","prearmed-sell-stop-shadow")) {
            Invoke-ResearchPython @("-m","polyreversal.fee_precision_audit","--state","data/$state.sqlite")
        }
    }
    if ($Action -eq "Indicators") {
        Invoke-ResearchPython @("-m","polyreversal.indicator_report")
    }
    if ($Action -eq "Trend") {
        Invoke-ResearchPython @("-m","polyreversal.trend_gate_study")
    }
} finally {
    Pop-Location
}

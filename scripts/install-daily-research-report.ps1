param([string]$TaskName = 'PolyReversal Daily Research Report')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = (Resolve-Path (Join-Path $root '.runtime/python.exe')).Path
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    throw "Scheduled task '$TaskName' already exists. Inspect it before replacing it."
}
$action = New-ScheduledTaskAction -Execute $python -Argument '-B -m polyreversal.daily_research_report' -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At '00:20'
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 15)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
Write-Output "Installed $TaskName for 00:20 local time. Runs while this Windows user is signed in."

# GUARD: JobHunterWSLWatchdog is DISABLED. Prod is Windows JobHunterNativeStart.
# Do not run this unless rolling back to WSL (see TOOLS.md).
# Install ONE Windows scheduled task: JobHunterWSLWatchdog (every 10m).
# Removes legacy keepalive / duplicate boot tasks.
#
# Run on SPIDERMAN as yoges:
#   powershell -ExecutionPolicy Bypass -File scripts\windows_install_wsl_keepalive_task.ps1
$ErrorActionPreference = "Stop"
$UserHome = $env:USERPROFILE
$WatchBat = Join-Path $UserHome "jobhunter_wsl_watchdog.bat"
$WatchPs1 = Join-Path $UserHome "job-hunter\scripts\windows_wsl_watchdog_tick.ps1"

@(
"@echo off",
"powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$WatchPs1`""
) | Set-Content -Path $WatchBat -Encoding ASCII

function Invoke-Schtasks([string[]]$Args) {
  $prev = $ErrorActionPreference
  $ErrorActionPreference = 'SilentlyContinue'
  $out = & schtasks @Args 2>&1 | Out-String
  $code = $LASTEXITCODE
  $ErrorActionPreference = $prev
  return @{ Code = $code; Out = $out }
}

$legacyTasks = @(
  "JobHunterWSLKeepAlive",
  "JobHunterWSLKeepAliveLogon",
  "JobHunterWSLWatchdogBoot"
)
foreach ($legacy in $legacyTasks) {
  Invoke-Schtasks @('/Delete', '/TN', $legacy, '/F') | Out-Null
  Write-Host "Removed legacy task (if existed): $legacy"
}

$keepBat = Join-Path $UserHome "jobhunter_wsl_keepalive.bat"
if (Test-Path -LiteralPath $keepBat) {
  Remove-Item -LiteralPath $keepBat -Force -ErrorAction SilentlyContinue
  Write-Host "Removed legacy keepalive bat: $keepBat"
}

# schtasks CLI is reliable on SPIDERMAN (XML/S4U often fails for yoges).
$r = Invoke-Schtasks @(
  '/Create', '/TN', 'JobHunterWSLWatchdog', '/TR', $WatchBat,
  '/SC', 'MINUTE', '/MO', '10', '/RU', $env:USERNAME, '/RL', 'HIGHEST', '/F'
)
if ($r.Code -ne 0) {
  throw "schtasks watchdog failed: $($r.Out)"
}

Start-ScheduledTask -TaskName "JobHunterWSLWatchdog" -ErrorAction SilentlyContinue

Write-Host "Installed JobHunterWSLWatchdog (every 10m) -> $WatchBat"
$q = Invoke-Schtasks @('/Query', '/TN', 'JobHunterWSLWatchdog', '/V', '/FO', 'LIST')
if ($q.Code -eq 0) { Write-Host $q.Out } else { Write-Host "Query failed: $($q.Out)" }

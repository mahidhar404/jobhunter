# Install Windows Task Scheduler job for native dashboard (replaces WSL systemd for UI only).
#
# DO NOT RUN IN PROD until windows_run_dashboard.ps1 preflight passes (fcntl port done).
#
# Usage (after porting):
#   powershell -ExecutionPolicy Bypass -File scripts\windows_install_dashboard_task.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\windows_install_dashboard_task.ps1 -DisableWslDashboard
param(
    [switch]$DisableWslDashboard
)

$ErrorActionPreference = "Stop"
$Repo = Join-Path $env:USERPROFILE "job-hunter"
$RunPs1 = Join-Path $Repo "scripts\windows_run_dashboard.ps1"
$UserSid = ([System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value)

if (-not (Test-Path -LiteralPath $RunPs1)) {
    throw "Missing $RunPs1"
}

# Preflight must pass before we register a always-on task.
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $RunPs1 -PreflightOnly
if ($LASTEXITCODE -ne 0) {
    Write-Host "Preflight failed - task NOT installed. Fix blockers first." -ForegroundColor Red
    exit 1
}

$taskXml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Job-hunter dashboard (Windows native Python :8787)</Description>
    <URI>\JobHunterDashboardWindows</URI>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled></LogonTrigger>
    <BootTrigger><Enabled>true</Enabled><Delay>PT1M</Delay></BootTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>$UserSid</UserId>
      <LogonType>S4U</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Hidden>true</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>powershell.exe</Command>
      <Arguments>-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "$RunPs1"</Arguments>
      <WorkingDirectory>$Repo</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@

$tmp = Join-Path $env:TEMP "JobHunterDashboardWindows.xml"
$taskXml | Out-File -FilePath $tmp -Encoding Unicode
schtasks /Delete /TN JobHunterDashboardWindows /F 2>$null | Out-Null
schtasks /Create /TN JobHunterDashboardWindows /XML $tmp /F
Remove-Item $tmp -Force

Write-Host "Installed \JobHunterDashboardWindows -> $RunPs1"

if ($DisableWslDashboard) {
    Write-Host "Disabling WSL dashboard systemd (poll unchanged)..."
    wsl.exe -d Ubuntu -u root -- systemctl disable --now jobhunter-dashboard 2>&1
    Write-Host "Remove stale portproxy (dashboard binds Windows directly):"
    Write-Host "  netsh interface portproxy delete v4tov4 listenport=8787 listenaddress=0.0.0.0"
}

Write-Host "Start now: Start-ScheduledTask -TaskName JobHunterDashboardWindows"

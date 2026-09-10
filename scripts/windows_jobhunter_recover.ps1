# Post-reboot JobHunter recovery (no desktop, no stored password).
#
# SSH operator tool + optional S4U scheduled task JobHunterNativeRecover.
# Starts the same singleton bat as JobHunterNativeStart if :8787 is down.
# Does not start WSL. Does not enable JobHunterWSLWatchdog.
# Does not unlock the Windows session / store a login password.
# Poll child is process-lifetime singleton (jobhunter.poll_singleton): Recover
# / supervisor must not spawn a second continuous_poll beside a live one.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows_jobhunter_recover.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows_jobhunter_recover.ps1 -InstallTask
#
# schtasks /Create /NP prompts for a password on this box. Register-ScheduledTask
# -LogonType S4U does not. Keep JobHunterNativeStart as InteractiveToken.

param(
    [switch]$InstallTask
)

$ErrorActionPreference = 'Continue'
$Repo = 'C:\Users\yoges\job-hunter'
$Bat = Join-Path $Repo 'scripts\windows_jobhunter_start.bat'
$RecoverTask = 'JobHunterNativeRecover'
$WatchdogTask = 'JobHunterWSLWatchdog'
$Port = 8787

function Write-RecoverLog([string]$Message) {
    $ts = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    $line = "$ts $Message"
    $log = Join-Path $Repo 'logs\jobhunter-native-recover.log'
    try {
        $dir = Split-Path -Parent $log
        if (-not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Path $dir -Force | Out-Null
        }
        Add-Content -Path $log -Value $line -ErrorAction Stop
    } catch {
        Write-Host $line
    }
    Write-Host $line
}

function Test-BuildOurs {
    try {
        $resp = & curl.exe -sf --max-time 3 "http://127.0.0.1:${Port}/api/build" 2>$null
        if (-not $resp) { return $false }
        return ($resp -match 'build_id' -and $resp -match '"port":\s*8787')
    } catch {
        return $false
    }
}

function Assert-WatchdogDisabled {
    $wd = Get-ScheduledTask -TaskName $WatchdogTask -ErrorAction SilentlyContinue
    if ($wd -and $wd.State -ne 'Disabled') {
        throw 'JobHunterWSLWatchdog is not Disabled — aborting (will not start WSL)'
    }
}

function Ensure-BootServices {
    foreach ($name in @('sshd', 'Tailscale')) {
        $svc = Get-Service -Name $name -ErrorAction SilentlyContinue
        if (-not $svc) {
            Write-RecoverLog "warn: service $name not found"
            continue
        }
        if ($svc.StartType -ne 'Automatic') {
            Set-Service -Name $name -StartupType Automatic
            Write-RecoverLog "set $name StartType=Automatic"
        }
        if ($svc.Status -ne 'Running') {
            Start-Service -Name $name
            Write-RecoverLog "started $name"
        }
    }

    $sshRule = Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue
    if ($sshRule -and $sshRule.Enabled -ne 'True') {
        Enable-NetFirewallRule -Name 'OpenSSH-Server-In-TCP'
        Write-RecoverLog 'enabled firewall OpenSSH-Server-In-TCP (Private)'
    }
}

function Invoke-RecoverStart {
    Assert-WatchdogDisabled
    if (Test-BuildOurs) {
        Write-RecoverLog 'skip: :8787 already ours (JH /api/build)'
        exit 0
    }
    if (-not (Test-Path -LiteralPath $Bat)) {
        Write-RecoverLog "error: missing $Bat"
        exit 1
    }
    Write-RecoverLog "exec: $Bat (no WSL; start.ps1 stop-then-start if lock held)"
    & $Bat
    $rc = $LASTEXITCODE
    Write-RecoverLog "start bat exited $rc"
    if (Test-BuildOurs) { exit 0 }
    exit $rc
}

function Install-RecoverTask {
    Assert-WatchdogDisabled
    if (-not (Test-Path -LiteralPath $Bat)) {
        throw "missing wrapper bat: $Bat"
    }
    Ensure-BootServices

    $action = New-ScheduledTaskAction -Execute $Bat -WorkingDirectory $Repo
    $principal = New-ScheduledTaskPrincipal -UserId 'yoges' -LogonType S4U -RunLevel Highest
    $startup = New-ScheduledTaskTrigger -AtStartup
    $startup.Delay = 'PT2M'
    $repeat = New-ScheduledTaskTrigger -Once -At ((Get-Date).Date) `
        -RepetitionInterval (New-TimeSpan -Minutes 10) `
        -RepetitionDuration (New-TimeSpan -Days 3650)
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -Hidden
    $settings.ExecutionTimeLimit = 'PT0S'
    $settings.DisallowStartOnRemoteAppSession = $false

    Register-ScheduledTask -TaskName $RecoverTask `
        -Action $action `
        -Trigger @($startup, $repeat) `
        -Principal $principal `
        -Settings $settings `
        -Force | Out-Null

    $info = Get-ScheduledTask -TaskName $RecoverTask
    Write-RecoverLog ("installed {0} State={1} LogonType={2} User={3} RunLevel={4}" -f `
        $RecoverTask, $info.State, $info.Principal.LogonType, `
        $info.Principal.UserId, $info.Principal.RunLevel)
    Write-Host "JobHunterNativeStart left unchanged (InteractiveToken)."
    Write-Host "JobHunterWSLWatchdog stays deleted/disabled (do not recreate)."
}

if ($InstallTask) {
    Install-RecoverTask
    return
}

Invoke-RecoverStart

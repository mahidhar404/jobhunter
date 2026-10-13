# Poll singleton enforced in Python (jobhunter.poll_singleton); Recover must not force a second poll.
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
$StartPs1 = Join-Path $Repo 'scripts\windows_jobhunter_start.ps1'
$RecoverPs1 = Join-Path $Repo 'scripts\windows_jobhunter_recover.ps1'
$RecoverVbs = Join-Path $Repo 'scripts\windows_jobhunter_recover.vbs'
$Py = Join-Path $Repo '.venv-win\Scripts\python.exe'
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

function Test-PortListening {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
        $ok = $iar.AsyncWaitHandle.WaitOne(400)
        if ($ok) {
            $client.EndConnect($iar) | Out-Null
            $client.Close()
            return $true
        }
        $client.Close()
        return $false
    } catch {
        return $false
    }
}

function Test-HttpBuildOurs {
    # Strict HTTP probe with hard timeout. TCP-up alone is NOT healthy —
    # wedged listeners (accept, no response) caused Serve 502 / Mac ERR_FAILED.
    try {
        $resp = & curl.exe -sf --max-time 5 "http://127.0.0.1:${Port}/api/build" 2>$null
        if ($resp -and ($resp -match 'build_id') -and ($resp -match '"port":\s*8787')) {
            return $true
        }
    } catch { }
    return $false
}

function Test-HttpJobsOk {
    # /api/build can stay 200 while /api/jobs NameError-crashes every request
    # (adopted jobs_store globals). Empty reply / curl 52 → HTTP 000.
    try {
        $code = & curl.exe -sS -o NUL -w '%{http_code}' --max-time 8 "http://127.0.0.1:${Port}/api/jobs?queue=open&limit=1" 2>$null
        if ($code -eq '200' -or $code -eq '304') { return $true }
    } catch { }
    return $false
}

function Test-BuildOurs {
    if (Test-HttpBuildOurs) { return $true }
    if (Test-Path -LiteralPath $Py) {
        try {
            & $Py -c "from jobhunter.health import dashboard_build_is_ours; raise SystemExit(0 if dashboard_build_is_ours() else 1)"
            if ($LASTEXITCODE -eq 0) { return $true }
        } catch { }
    }
    return $false
}

function Test-StartAlreadyRunning {
    $procs = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
        $_.CommandLine -and ($_.CommandLine -like '*-m jobhunter start*')
    })
    return ($procs.Count -gt 0)
}

function Test-DashboardImportOk {
    # Catch ImportError / syntax crash BEFORE thrashing start for 90s.
    # 2026-09-13: missing discovery_complete helpers left poll up and :8787 dead.
    if (-not (Test-Path -LiteralPath $Py)) { return $true }
    try {
        & $Py -c @"
import sys
sys.path[:0] = [r'C:\Users\yoges\job-hunter\dashboard', r'C:\Users\yoges\job-hunter\scripts']
from discovery_complete import (
    KEEP_ON_BULK_EMPTY_DELETED_REASONS,
    SILENT_PRUNE_REASONS,
    deleted_reason_counts_from_jobs,
    is_silent_deleted_job,
    rollup_deleted_reason_counts,
)
import jobs_list
import http_jobs
print('ok')
"@ 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Invoke-ForceStopSupervisor {
    if (-not (Test-Path -LiteralPath $Py)) { return }
    Write-RecoverLog 'force-stop: supervisor alive or port wedged without /api/build'
    try {
        & $Py -m jobhunter stop 2>$null | Out-Null
    } catch { }
    Start-Sleep -Seconds 2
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

function Ensure-TailscaleServe {
    # Persist Serve across Tailscale upgrades / resets. Idempotent.
    try {
        $serve = & tailscale serve status 2>$null | Out-String
        if ($serve -match '127\.0\.0\.1:8787' -or $serve -match 'localhost:8787') {
            return
        }
        Write-RecoverLog 'warn: Tailscale Serve missing :8787 — re-applying'
        & tailscale serve --bg --yes http://127.0.0.1:8787 2>$null | Out-Null
        Write-RecoverLog 'ok: Tailscale Serve -> http://127.0.0.1:8787'
    } catch {
        Write-RecoverLog "warn: Tailscale Serve ensure failed: $($_.Exception.Message)"
    }
}

function Invoke-RecoverStart {
    Assert-WatchdogDisabled
    Ensure-BootServices
    Ensure-TailscaleServe
    $buildOurs = Test-HttpBuildOurs
    if ($buildOurs -and (Test-HttpJobsOk)) {
        Write-RecoverLog 'skip: :8787 already ours (JH /api/build + /api/jobs)'
        exit 0
    }
    if (-not (Test-DashboardImportOk)) {
        Write-RecoverLog 'error: dashboard import preflight failed (jobs_list/discovery_complete) — fix code before recycle thrash'
        exit 1
    }
    $listening = Test-PortListening
    $startAlive = Test-StartAlreadyRunning
    $jobsWedge = $buildOurs -and -not (Test-HttpJobsOk)
    # Port up but /api/build not ours = wedged/foreign. Build ours but /api/jobs
    # empty-reply = adopt/NameError jobs wedge (Mac Loading jobs…). Supervisor
    # alive without HTTP = crash-loop. Force stop first so async start.bat
    # does not hit lock-busy / wait-15s thrash.
    if ($listening -or $startAlive -or $jobsWedge) {
        if ($jobsWedge) {
            Write-RecoverLog 'warn: /api/build ours but /api/jobs dead — jobs-wedge recycle'
        } elseif ($listening) {
            Write-RecoverLog 'warn: :8787 TCP up but HTTP /api/build dead — wedged recycle'
        } else {
            Write-RecoverLog 'warn: jobhunter start running but :8787 not serving — crash-loop recycle'
        }
        Invoke-ForceStopSupervisor
    }
    if (-not (Test-Path -LiteralPath $StartPs1)) {
        Write-RecoverLog "error: missing $StartPs1"
        exit 1
    }
    # start.bat -> start.ps1 -> `jobhunter start` never exits on success.
    # Waiting on & $Bat blocks this Recover instance; IgnoreNew then drops
    # 10-min ticks for hours. Fire-and-forget, then poll health briefly.
    Write-RecoverLog "exec-async: hidden start.ps1 (no WSL; poll /api/build+/api/jobs up to 90s)"
    try {
        Start-Process -FilePath 'powershell.exe' `
            -ArgumentList @('-NoProfile', '-WindowStyle', 'Hidden', '-ExecutionPolicy', 'Bypass', '-File', $StartPs1) `
            -WorkingDirectory $Repo `
            -WindowStyle Hidden | Out-Null
    } catch {
        Write-RecoverLog "error: Start-Process bat failed: $($_.Exception.Message)"
        exit 1
    }
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 2
        if ((Test-HttpBuildOurs) -and (Test-HttpJobsOk)) {
            Write-RecoverLog 'ok: :8787 ours after async start (JH /api/build + /api/jobs)'
            exit 0
        }
    }
    $stillListen = Test-PortListening
    if ($stillListen) {
        Write-RecoverLog 'error: :8787 listen-but-no-HTTP within 90s (wedged) — next tick will force-stop'
    } else {
        Write-RecoverLog 'error: :8787 not ours within 90s after async start'
    }
    exit 1
}

function Install-RecoverTask {
    Assert-WatchdogDisabled
    if (-not (Test-Path -LiteralPath $StartPs1)) {
        throw "missing start wrapper: $StartPs1"
    }
    Ensure-BootServices

    if (-not (Test-Path -LiteralPath $RecoverVbs)) {
        throw "missing hidden wrapper vbs: $RecoverVbs"
    }
    $action = New-ScheduledTaskAction `
        -Execute 'wscript.exe' `
        -Argument ('//nologo //B "{0}"' -f $RecoverVbs) `
        -WorkingDirectory $Repo
    $principal = New-ScheduledTaskPrincipal -UserId 'yoges' -LogonType S4U -RunLevel Highest
    $startup = New-ScheduledTaskTrigger -AtStartup
    $startup.Delay = 'PT2M'
    $repeat = New-ScheduledTaskTrigger -Once -At ((Get-Date).Date) `
        -RepetitionInterval (New-TimeSpan -Minutes 10) `
        -RepetitionDuration (New-TimeSpan -Days 3650)
    # Cap runtime so a hung Recover cannot block IgnoreNew ticks forever.
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 3) `
        -Hidden
    $settings.ExecutionTimeLimit = 'PT3M'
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

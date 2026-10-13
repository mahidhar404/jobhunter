# Native Windows JobHunter start wrapper (SPIDERMAN).
#
# Scheduled task JobHunterNativeStart should run the sibling .vbs (wscript, no
# console). The .bat is compat only — a .bat /TR keeps cmd.exe visible.
# Task triggers: AtStartup (2m delay) + AtLogon + SessionUnlock/ConsoleConnect.
# RestartCount 999. InteractiveToken cannot start at boot before a desktop
# session; Fast Startup power-off also skips Boot/Logon.
# Periodic keepalive is JobHunterNativeRecover (S4U, every 10 min) — not a
# 5-min NativeStart calendar repeat. See scripts/windows_jobhunter_recover.ps1.
#
# Trampoline: .venv-win\Scripts\python.exe is a venv launcher stub that stays
# alive as parent of Python311\python.exe. That pair is ONE process tree —
# never taskkill one "duplicate" python. Stop with `python -m jobhunter stop`
# (taskkill /T on the supervisor), not by picking a stub vs interpreter.
#
# Singleton: no-op (exit 0) only if GET /api/build returns JobHunter JSON.
# If the supervisor lock is held (or start is running) but /api/build is down:
#   python -m jobhunter stop, then start. Doctor FAILs on a stranger :8787.
#
# Do not re-enable JobHunterWSLWatchdog. Do not start WSL units.
param(
    [switch]$InstallTask
)

$ErrorActionPreference = 'Continue'
$Repo = 'C:\Users\yoges\job-hunter'
$Py = Join-Path $Repo '.venv-win\Scripts\python.exe'
$Bat = Join-Path $Repo 'scripts\windows_jobhunter_start.bat'
$Vbs = Join-Path $Repo 'scripts\windows_jobhunter_start.vbs'
$Lock = Join-Path $Repo 'logs\run_locks\jobhunter-supervisor.lock'
$Port = 8787

function Write-StartLog([string]$Message) {
    $ts = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    $line = "$ts $Message"
    $log = Join-Path $Repo 'logs\jobhunter-native-start.log'
    try {
        $dir = Split-Path -Parent $log
        if (-not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Path $dir -Force | Out-Null
        }
        Add-Content -Path $log -Value $line -ErrorAction Stop
    } catch {
        Write-Host $line
    }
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

function Test-BuildOurs {
    try {
        $resp = & curl.exe -sf --max-time 3 "http://127.0.0.1:${Port}/api/build" 2>$null
        if ($resp -and ($resp -match 'build_id') -and ($resp -match '"port":\s*8787')) {
            return $true
        }
    } catch { }
    if (Test-Path -LiteralPath $Py) {
        try {
            & $Py -c "from jobhunter.health import dashboard_build_is_ours; raise SystemExit(0 if dashboard_build_is_ours() else 1)"
            if ($LASTEXITCODE -eq 0) { return $true }
        } catch { }
    }
    return $false
}

function Test-HttpJobsOk {
    # /api/build can stay 200 while /api/jobs NameError-crashes (jobs wedge).
    try {
        $code = & curl.exe -sS -o NUL -w '%{http_code}' --max-time 8 "http://127.0.0.1:${Port}/api/jobs?queue=open&limit=1" 2>$null
        if ($code -eq '200' -or $code -eq '304') { return $true }
    } catch { }
    return $false
}

function Test-SupervisorLockHeld {
    if (-not (Test-Path -LiteralPath $Lock)) { return $false }
    try {
        $fh = [System.IO.File]::Open(
            $Lock,
            [System.IO.FileMode]::Open,
            [System.IO.FileAccess]::Read,
            [System.IO.FileShare]::None
        )
        $fh.Close()
        return $false
    } catch {
        return $true
    }
}

function Test-StartAlreadyRunning {
    $procs = @(Get-CimInstance Win32_Process | Where-Object {
        $_.CommandLine -and ($_.CommandLine -like '*-m jobhunter start*')
    })
    return ($procs.Count -gt 0)
}

function Import-JobHunterEnvFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    Get-Content -LiteralPath $Path -ErrorAction SilentlyContinue | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith('#')) { return }
        if ($line.StartsWith('export ')) { $line = $line.Substring(7).Trim() }
        $eq = $line.IndexOf('=')
        if ($eq -lt 1) { return }
        $key = $line.Substring(0, $eq).Trim()
        $val = $line.Substring($eq + 1).Trim()
        if (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'"))) {
            if ($val.Length -ge 2) { $val = $val.Substring(1, $val.Length - 2) }
        }
        # WSL leftovers confuse native start/fill (LinkedIn Chrome itself is untouched).
        if ($val -match '/mnt/c/' -or $val -match '172\.17\.16\.1') { return }
        if ($key -match '^[A-Za-z_][A-Za-z0-9_]*$') {
            Set-Item -Path "Env:$key" -Value $val
        }
    }
}

function Import-FillWorkerTokenFile([string]$Path) {
    if ($env:JOBHUNTER_FILL_WORKER_TOKEN) { return }
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $tok = (Get-Content -LiteralPath $Path -Raw -ErrorAction SilentlyContinue)
    if ($null -eq $tok) { return }
    $tok = $tok.Trim()
    if ($tok) { $env:JOBHUNTER_FILL_WORKER_TOKEN = $tok }
}

function Import-JobHunterRuntimeEnv {
    Import-JobHunterEnvFile (Join-Path $Repo 'logs\dashboard.env')
    Import-JobHunterEnvFile (Join-Path $Repo 'logs\fill-worker.env')
    Import-FillWorkerTokenFile (Join-Path $Repo 'logs\fill_worker_token')
    if (-not $env:JOBHUNTER_FILL_WORKER_URL) {
        $env:JOBHUNTER_FILL_WORKER_URL = 'http://100.88.62.64:8791'
    }
    if (-not $env:JOBHUNTER_FILL_WORKER_CALLBACK_HOST) {
        $env:JOBHUNTER_FILL_WORKER_CALLBACK_HOST = '100.105.181.12'
    }
    # Resume PDF compile (PartyRock Generate). Prefer dashboard.env / User env;
    # fall back to the Windows install under %LOCALAPPDATA%\JobHunter\bin.
    if (-not $env:JOBHUNTER_TECTONIC_BIN) {
        $tec = Join-Path $env:LOCALAPPDATA 'JobHunter\bin\tectonic.exe'
        if (Test-Path -LiteralPath $tec) {
            $env:JOBHUNTER_TECTONIC_BIN = $tec
        }
    }
    $jhBin = Join-Path $env:LOCALAPPDATA 'JobHunter\bin'
    if ((Test-Path -LiteralPath $jhBin) -and ($env:Path -notlike "*${jhBin}*")) {
        $env:Path = "$jhBin;$env:Path"
    }
}

function Invoke-JobHunterStopThenStartPrep {
    if (-not (Test-Path -LiteralPath $Py)) { return }
    Write-StartLog 'stop: /api/build not ours — python -m jobhunter stop then start'
    & $Py -m jobhunter stop
    Start-Sleep -Seconds 2
}

function Test-LinkedInResolveCdp {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect('127.0.0.1', 18801, $null, $null)
        $ok = $iar.AsyncWaitHandle.WaitOne(300)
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

function Ensure-LinkedInResolveChromeBestEffort {
    # Best-effort relaunch of ChromeLinkedInResolve (:18801) after reboot/logon.
    # NativeStart is InteractiveToken — safe for schtasks /IT. Does NOT fix DPAPI;
    # Resolve still needs Yogesh login once + leave window open for CDP cookie fallback.
    # Never touches PartyRock (:18800). Never blocks or fails NativeStart.
    if (Test-LinkedInResolveCdp) {
        Write-StartLog 'linkedin-resolve: CDP :18801 already up'
        return
    }
    $liPs1 = Join-Path $Repo 'scripts\open_linkedin_windows.ps1'
    if (-not (Test-Path -LiteralPath $liPs1)) {
        Write-StartLog 'linkedin-resolve: open_linkedin_windows.ps1 missing — skip'
        return
    }
    try {
        Write-StartLog 'linkedin-resolve: CDP :18801 down — skip auto-launch (on-demand only; use -NoSchTask)'
        # On-demand LinkedIn Chrome: worker/drip calls ensure_linkedin_resolve_browser.
        # Do not schtasks-relaunch idle Chrome from NativeStart.
    } catch {
        Write-StartLog "linkedin-resolve: launch failed: $($_.Exception.Message)"
    }
}

function Invoke-JobHunterStart {
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    Import-JobHunterRuntimeEnv
    # Native Windows is the Tailscale server. OmniDex/phone are thin clients —
    # last-tab pagehide / refresh must not POST /api/shutdown and kill :8787.
    $env:JOB_HUNTER_UI_LIFECYCLE = '0'
    # LinkedIn Resolve Chrome is on-demand (open_linkedin_windows.ps1 -NoSchTask).
    # Do not pin :18801 at NativeStart — idle closer owns shutdown of that profile.
    $buildOurs = Test-BuildOurs
    if ($buildOurs -and (Test-HttpJobsOk)) {
        Write-StartLog 'skip: :8787 already ours (/api/build + /api/jobs)'
        exit 0
    }
    if ($buildOurs -and -not (Test-HttpJobsOk)) {
        Write-StartLog 'warn: /api/build ours but /api/jobs dead — jobs-wedge recycle'
        Invoke-JobHunterStopThenStartPrep
    }
    # Port listening without /api/build = wedged/foreign. Recycle instead of
    # skipping (skip left Recover/NativeStart unable to heal a stuck :8787).
    if (-not $buildOurs -and (Test-PortListening)) {
        Write-StartLog 'warn: :8787 listening but /api/build not ours — stop-then-start'
        Invoke-JobHunterStopThenStartPrep
    }
    if (Test-StartAlreadyRunning) {
        $waited = $false
        for ($i = 0; $i -lt 15; $i++) {
            Start-Sleep -Seconds 1
            if ((Test-BuildOurs) -and (Test-HttpJobsOk)) {
                Write-StartLog 'skip: :8787 became ours while start running (/api/build + /api/jobs)'
                exit 0
            }
            $waited = $true
        }
        if ($waited) {
            Write-StartLog 'start running but /api/build still down after 15s'
        }
        Invoke-JobHunterStopThenStartPrep
    } elseif (Test-SupervisorLockHeld) {
        Invoke-JobHunterStopThenStartPrep
    }
    if (-not (Test-Path -LiteralPath $Py)) {
        Write-StartLog "error: missing $Py"
        exit 1
    }
    Set-Location -LiteralPath $Repo
    $fillUrl = $env:JOBHUNTER_FILL_WORKER_URL
    $fillHost = $env:JOBHUNTER_FILL_WORKER_CALLBACK_HOST
    $fillTok = if ($env:JOBHUNTER_FILL_WORKER_TOKEN) { 'set' } else { 'MISSING' }
    Write-StartLog "exec: $Py -m jobhunter start fill_url=$fillUrl callback_host=$fillHost token=$fillTok"
    # Tee doctor/supervisor prints to a file — the launcher window is hidden.
    $supLog = Join-Path $Repo 'logs\jobhunter-supervisor.log'
    try {
        $dir = Split-Path -Parent $supLog
        if (-not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Path $dir -Force | Out-Null
        }
    } catch { }
    & $Py -m jobhunter start *>> $supLog
    $rc = $LASTEXITCODE
    if ($rc -eq 2) {
        Write-StartLog 'skip: lock busy (exit 2 -> 0)'
        exit 0
    }
    Write-StartLog "jobhunter start exited $rc"
    exit $rc
}

function Invoke-Schtasks([string[]]$Args) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'SilentlyContinue'
    $out = & schtasks @Args 2>&1 | Out-String
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    return @{ Code = $code; Out = $out }
}

function Install-NativeStartTask {
    if (-not (Test-Path -LiteralPath $Vbs)) {
        throw "missing hidden wrapper vbs: $Vbs"
    }

    $tr = "wscript.exe //nologo //B `"$Vbs`""
    # schtasks CLI is reliable on SPIDERMAN (XML/S4U often fails for yoges).
    # Keep InteractiveToken (no new password). Do not disable this task.
    $r = Invoke-Schtasks @(
        '/Change', '/TN', 'JobHunterNativeStart', '/TR', $tr, '/ENABLE'
    )
    if ($r.Code -ne 0) {
        $r = Invoke-Schtasks @(
            '/Create', '/TN', 'JobHunterNativeStart', '/TR', $tr,
            '/SC', 'ONLOGON', '/RU', $env:USERNAME, '/F'
        )
        if ($r.Code -ne 0) {
            throw "schtasks create failed: $($r.Out)"
        }
    }

    $action = New-ScheduledTaskAction `
        -Execute 'wscript.exe' `
        -Argument ('//nologo //B "{0}"' -f $Vbs) `
        -WorkingDirectory $Repo
    $logonUser = "$env:COMPUTERNAME\$env:USERNAME"
    $logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $startup = New-ScheduledTaskTrigger -AtStartup
    $startup.Delay = 'PT2M'
    # Fast Startup / Start-menu power-off does NOT fire Boot or Logon (kernel
    # hibernates; session is restored). SessionUnlock covers the lock screen
    # after resume. Periodic probe is JobHunterNativeRecover (10 min S4U),
    # not a NativeStart calendar repeat (that re-fired while Running).
    $triggers = @($startup, $logon)
    foreach ($state in @(8, 1)) {
        # 8 = SessionUnlock, 1 = ConsoleConnect
        try {
            $cls = Get-CimClass -ClassName MSFT_TaskSessionStateChangeTrigger `
                -Namespace Root/Microsoft/Windows/TaskScheduler
            $triggers += New-CimInstance -CimClass $cls -ClientOnly -Property @{
                Enabled     = $true
                StateChange = $state
                UserId      = $logonUser
            }
        } catch {
            Write-StartLog "session-state trigger $state skipped: $($_.Exception.Message)"
        }
    }

    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -MultipleInstances IgnoreNew `
        -RestartCount 999 `
        -RestartInterval (New-TimeSpan -Minutes 1) `
        -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -Hidden
    $settings.ExecutionTimeLimit = 'PT0S'
    $settings.DisallowStartOnRemoteAppSession = $false
    $settings.IdleSettings.StopOnIdleEnd = $false
    $settings.IdleSettings.RestartOnIdle = $false

    # Keep existing principal (InteractiveToken). S4U / RunWhetherUserLoggedOn
    # has failed on this box without storing a password — do not force it.
    # InteractiveToken + BootTrigger cannot start before a desktop session exists;
    # Delay + Unlock close that gap. Recover (10 min) is the periodic probe.
    try {
        Set-ScheduledTask -TaskName 'JobHunterNativeStart' `
            -Action $action -Trigger $triggers -Settings $settings | Out-Null
    } catch {
        Write-StartLog "Set-ScheduledTask (full) failed: $($_.Exception.Message)"
        # Retry without session-state triggers (UserId mapping can fail).
        try {
            Set-ScheduledTask -TaskName 'JobHunterNativeStart' `
                -Action $action -Trigger @($startup, $logon) `
                -Settings $settings | Out-Null
            Write-Host 'JobHunterNativeStart updated without session-state triggers'
        } catch {
            Write-StartLog "Set-ScheduledTask (core) failed: $($_.Exception.Message)"
            throw
        }
    }

    $wd = Get-ScheduledTask -TaskName 'JobHunterWSLWatchdog' -ErrorAction SilentlyContinue
    if ($wd -and $wd.State -ne 'Disabled') {
        throw 'JobHunterWSLWatchdog is not Disabled — aborting (will not touch it)'
    }

    $info = Get-ScheduledTask -TaskName 'JobHunterNativeStart'
    $triggers = ($info.Triggers | ForEach-Object { $_.CimClass.CimClassName }) -join ','
    Write-Host "JobHunterNativeStart updated. State=$($info.State) Triggers=$triggers Action=wscript $Vbs"
    Write-Host "Principal LogonType=$($info.Principal.LogonType) User=$($info.Principal.UserId)"
    Write-Host "RestartCount=$($info.Settings.RestartCount) MultipleInstances=$($info.Settings.MultipleInstances)"
}

if ($InstallTask) {
    Install-NativeStartTask
    return
}

Invoke-JobHunterStart

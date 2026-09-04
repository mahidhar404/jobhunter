# Native Windows JobHunter start wrapper (SPIDERMAN).
#
# Scheduled task JobHunterNativeStart should run the sibling .bat, which sets
# PYTHONUTF8=1 / PYTHONIOENCODING=utf-8 then execs this script.
# Task triggers: AtStartup (2m delay) + AtLogon + SessionUnlock/ConsoleConnect
# + every 5 min. RestartCount 999. InteractiveToken cannot start at boot
# before a desktop session; Fast Startup power-off also skips Boot/Logon.
#
# Trampoline: .venv-win\Scripts\python.exe is a venv launcher stub that stays
# alive as parent of Python311\python.exe. That pair is ONE process tree —
# never taskkill one "duplicate" python. Stop with `python -m jobhunter stop`
# (taskkill /T on the supervisor), not by picking a stub vs interpreter.
#
# Singleton: no-op (exit 0) if :8787 is already ours, supervisor lock is held,
# or `-m jobhunter start` is already running. Otherwise:
#   C:\Users\yoges\job-hunter\.venv-win\Scripts\python.exe -m jobhunter start
#
# Do not re-enable JobHunterWSLWatchdog. Do not start WSL units.
param(
    [switch]$InstallTask
)

$ErrorActionPreference = 'Continue'
$Repo = 'C:\Users\yoges\job-hunter'
$Py = Join-Path $Repo '.venv-win\Scripts\python.exe'
$Bat = Join-Path $Repo 'scripts\windows_jobhunter_start.bat'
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

function Test-BuildOurs {
    try {
        $resp = & curl.exe -sf --max-time 3 "http://127.0.0.1:${Port}/api/build" 2>$null
        if (-not $resp) { return $false }
        return ($resp -match 'build_id' -and $resp -match '"port":\s*8787')
    } catch {
        return $false
    }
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

function Invoke-JobHunterStart {
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    if (Test-BuildOurs) {
        Write-StartLog 'skip: :8787 already ours'
        exit 0
    }
    if (Test-SupervisorLockHeld) {
        Write-StartLog 'skip: supervisor lock held'
        exit 0
    }
    if (Test-StartAlreadyRunning) {
        Write-StartLog 'skip: jobhunter start already running'
        exit 0
    }
    if (-not (Test-Path -LiteralPath $Py)) {
        Write-StartLog "error: missing $Py"
        exit 1
    }
    Set-Location -LiteralPath $Repo
    Write-StartLog "exec: $Py -m jobhunter start (PYTHONUTF8=1 PYTHONIOENCODING=utf-8)"
    & $Py -m jobhunter start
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
    if (-not (Test-Path -LiteralPath $Bat)) {
        throw "missing wrapper bat: $Bat"
    }

    # schtasks CLI is reliable on SPIDERMAN (XML/S4U often fails for yoges).
    # Keep InteractiveToken (no new password). Do not disable this task.
    $r = Invoke-Schtasks @(
        '/Change', '/TN', 'JobHunterNativeStart', '/TR', $Bat, '/ENABLE'
    )
    if ($r.Code -ne 0) {
        $r = Invoke-Schtasks @(
            '/Create', '/TN', 'JobHunterNativeStart', '/TR', $Bat,
            '/SC', 'ONLOGON', '/RU', $env:USERNAME, '/F'
        )
        if ($r.Code -ne 0) {
            throw "schtasks create failed: $($r.Out)"
        }
    }

    $action = New-ScheduledTaskAction -Execute $Bat -WorkingDirectory $Repo
    $logonUser = "$env:COMPUTERNAME\$env:USERNAME"
    $logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $startup = New-ScheduledTaskTrigger -AtStartup
    $startup.Delay = 'PT2M'
    # Fast Startup / Start-menu power-off does NOT fire Boot or Logon (kernel
    # hibernates; session is restored). SessionUnlock covers the lock screen
    # after resume. 5-min repeat covers CTRL+C / 0xC000013A: Task Scheduler
    # treats that as a *stop*, so RestartOnFailure never runs.
    $repeat = New-ScheduledTaskTrigger -Once -At ((Get-Date).Date) `
        -RepetitionInterval (New-TimeSpan -Minutes 5) `
        -RepetitionDuration (New-TimeSpan -Days 3650)
    $triggers = @($startup, $logon, $repeat)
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
    # Delay + Unlock + 5-min repeat close that gap without storing a password.
    try {
        Set-ScheduledTask -TaskName 'JobHunterNativeStart' `
            -Action $action -Trigger $triggers -Settings $settings | Out-Null
    } catch {
        Write-StartLog "Set-ScheduledTask (full) failed: $($_.Exception.Message)"
        # Retry without session-state triggers (UserId mapping can fail).
        try {
            Set-ScheduledTask -TaskName 'JobHunterNativeStart' `
                -Action $action -Trigger @($startup, $logon, $repeat) `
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
    Write-Host "JobHunterNativeStart updated. State=$($info.State) Triggers=$triggers Action=$Bat"
    Write-Host "Principal LogonType=$($info.Principal.LogonType) User=$($info.Principal.UserId)"
    Write-Host "RestartCount=$($info.Settings.RestartCount) MultipleInstances=$($info.Settings.MultipleInstances)"
}

if ($InstallTask) {
    Install-NativeStartTask
    return
}

Invoke-JobHunterStart

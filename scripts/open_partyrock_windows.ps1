# Relaunch PartyRock in the persistent Windows Chrome profile on the
# *interactive* desktop (Session 1+), not Session 0.
#
# OmniDex web/worker often run under JobHunterNativeRecover (S4U / Session 0).
# Start-Process / subprocess.Popen of chrome.exe from Session 0 is invisible
# on AnyDesk / console - CDP may still answer on :18800, but Play App fails
# and Yogesh never sees a window. Mirror LinkedIn: schtasks /IT + space-free
# .bat /TR (Program Files must not be the /TR string).
#
# Profile: C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock
# Chrome:  C:\Program Files\Google\Chrome\Application\chrome.exe
# URL:     Best-Resume-v1 via partyrock_config.py (--test/--real select json key; same URL in prod)
# CDP:     :18800 (shared with tailor_resume.py)
#
# GPU: HKCU GpuPreference=1 (power saving / AMD iGPU). Do not pass --disable-gpu when
# routing to AMD — that was a software-GL stopgap during nvlddmkm TDR.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\open_partyrock_windows.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\open_partyrock_windows.ps1 -Real
#   powershell -ExecutionPolicy Bypass -File scripts\open_partyrock_windows.ps1 -NoSchTask
# From WSL:
#   powershell.exe -ExecutionPolicy Bypass -File C:\Users\yoges\job-hunter\scripts\open_partyrock_windows.ps1

param(
    [switch]$Test,
    [switch]$Real,
    [string]$Url = "",
    [switch]$NoSchTask,
    [switch]$NoWait
)

$ErrorActionPreference = "Stop"

$Chrome = if ($env:JOB_HUNTER_PARTYROCK_BROWSER) {
    $env:JOB_HUNTER_PARTYROCK_BROWSER
} else {
    "C:\Program Files\Google\Chrome\Application\chrome.exe"
}

$UserData = if ($env:PARTYROCK_CHROME_USER_DATA_DIR) {
    $env:PARTYROCK_CHROME_USER_DATA_DIR
} elseif ($env:JOB_HUNTER_PARTYROCK_USER_DATA) {
    $env:JOB_HUNTER_PARTYROCK_USER_DATA
} else {
    "C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock"
}

$CdpPort = if ($env:JOB_HUNTER_PARTYROCK_CDP_PORT) {
    [int]$env:JOB_HUNTER_PARTYROCK_CDP_PORT
} else {
    18800
}

$taskName = "JobHunterPartyRockChrome"
$Bat = Join-Path $PSScriptRoot "open_partyrock_windows.bat"
if (-not (Test-Path -LiteralPath $Bat)) {
    $Bat = "C:\Users\yoges\job-hunter\scripts\open_partyrock_windows.bat"
}
$Vbs = Join-Path $PSScriptRoot "open_partyrock_windows.vbs"
if (-not (Test-Path -LiteralPath $Vbs)) {
    $Vbs = "C:\Users\yoges\job-hunter\scripts\open_partyrock_windows.vbs"
}

function Invoke-Schtasks([string[]]$SchArgs) {
    # Do not name the parameter $Args - it collides with PowerShell's automatic
    # $args and can invoke bare `schtasks` (dumps every task, exit 0).
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    $out = & schtasks @SchArgs 2>&1 | Out-String
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    return @{ Code = $code; Out = $out }
}

function Test-Cdp {
    try {
        $null = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/version" -UseBasicParsing -TimeoutSec 2
        return $true
    } catch {
        return $false
    }
}

function Get-PartyRockChromeSessions {
    $sessions = @()
    Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        $cmd = $_.CommandLine
        if (-not $cmd) { return }
        if ($cmd -match 'ChromePartyRock' -or $cmd -match "remote-debugging-port=$CdpPort") {
            $sessions += [int]$_.SessionId
        }
    }
    return @($sessions | Select-Object -Unique)
}

function Stop-PartyRockChrome {
    Write-Host "Stopping PartyRock Chrome (Session 0 / stale CDP)..."
    Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        $cmd = $_.CommandLine
        if (-not $cmd) { return }
        if ($cmd -match 'ChromePartyRock') {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
    }
    $deadline = (Get-Date).AddSeconds(15)
    while ((Get-Date) -lt $deadline) {
        if (-not (Test-Cdp)) { break }
        Start-Sleep -Milliseconds 400
    }
}

# Resolve app URL when not passed (optional python helper in repo).
if (-not $Url) {
    $repoCandidates = @(
        (Join-Path $PSScriptRoot ".."),
        "C:\Users\yoges\job-hunter",
        "$env:USERPROFILE\job-hunter"
    )
    $modeArgs = @()
    if ($Real) { $modeArgs = @("--real") }
    elseif ($Test) { $modeArgs = @("--test-mode") }
    foreach ($root in $repoCandidates) {
        $cfg = Join-Path $root "scripts\partyrock_config.py"
        if (Test-Path -LiteralPath $cfg) {
            try {
                $py = Get-Command python -ErrorAction SilentlyContinue
                if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
                if ($py) {
                    $Url = (& $py.Source $cfg @modeArgs 2>$null | Select-Object -Last 1).Trim()
                }
            } catch { }
            if ($Url) { break }
        }
    }
}
if (-not $Url) {
    $Url = "https://partyrock.aws/"
}

if (-not (Test-Path -LiteralPath $Chrome)) {
    Write-Error "Chrome not found: $Chrome"
}
if (-not (Test-Path -LiteralPath $UserData)) {
    Write-Error "PartyRock profile missing (do not recreate casually): $UserData"
}

# Prefer AMD iGPU (power saving) for chrome.exe - avoids NVIDIA RTX TDR path.
# GpuPreference=1 is global per this chrome.exe path (all Chrome instances).
function Ensure-ChromeIgpuPreference {
    param([string]$ChromePath)
    $regPath = "HKCU:\Software\Microsoft\DirectX\UserGpuPreferences"
    try {
        if (-not (Test-Path -LiteralPath $regPath)) {
            New-Item -Path $regPath -Force | Out-Null
        }
        New-ItemProperty -Path $regPath -Name $ChromePath -PropertyType String -Value "GpuPreference=1;" -Force | Out-Null
        $got = (Get-Item -LiteralPath $regPath).GetValue($ChromePath)
        Write-Host "GPU_PREF: $ChromePath => $got (1=power saving / AMD iGPU)"
    } catch {
        Write-Host "GPU_PREF_WARN: could not set UserGpuPreferences: $_"
    }
}
Ensure-ChromeIgpuPreference -ChromePath $Chrome

$sessions = @(Get-PartyRockChromeSessions)
$cdpUp = Test-Cdp
$session0Only = $false
if ($sessions.Count -gt 0) {
    $session0Only = ($sessions | Where-Object { $_ -ne 0 }).Count -eq 0
}

if ($cdpUp -and $session0Only) {
    Write-Host "CDP :$CdpPort is up but Chrome is Session 0 only ($($sessions -join ',')) - invisible on interactive desktop. Relaunching via /IT."
    Stop-PartyRockChrome
    $cdpUp = $false
}

if ($cdpUp) {
    Write-Host "CDP already on :$CdpPort (sessions=$($sessions -join ',')) - opening PartyRock tab"
    if ($NoSchTask) {
        try { $sid = [System.Diagnostics.Process]::GetCurrentProcess().SessionId } catch { $sid = 1 }
        if ($sid -eq 0) {
            Write-Host "REFUSE: Session 0 cannot Start-Process PartyRock Chrome (use /IT schtask)"
            exit 2
        }
        Start-Process -FilePath $Chrome -ArgumentList @(
            "--user-data-dir=$UserData",
            $Url
        )
    } else {
        # Bounce through /IT so SSH / Session 0 callers do not spawn invisible Chrome.
        $null = Invoke-Schtasks @("/Run", "/TN", $taskName)
        if ($LASTEXITCODE -ne 0) {
            Start-Process -FilePath $Chrome -ArgumentList @(
                "--user-data-dir=$UserData",
                $Url
            )
        }
    }
    Write-Host "CDP_OK"
    Write-Host "PROFILE: $UserData"
    exit 0
}

Write-Host "Opening PartyRock (Windows Chrome + persistent profile) on interactive desktop"
Write-Host "  chrome   = $Chrome"
Write-Host "  profile  = $UserData"
Write-Host "  cdp      = $CdpPort"
Write-Host "  url      = $Url"
Write-Host "  NEVER wipe $UserData - login cookies live here."

$useSchTask = -not $NoSchTask

if ($useSchTask) {
    if (-not (Test-Path -LiteralPath $Vbs)) {
        Write-Error "missing wrapper vbs (hidden schtasks /TR; bat still launches Chrome): $Vbs"
    }
    # /TR is wscript + vbs (no console). Custom URL still uses the one-shot cmd
    # under Local\JobHunter; the vbs runs that cmd hidden when present.
    $cmdDir = Join-Path $env:LOCALAPPDATA "JobHunter"
    $cmdPath = Join-Path $cmdDir "LaunchPartyRockChrome.cmd"
    if ($Url -and $Url -ne "https://partyrock.aws/") {
        if (-not (Test-Path -LiteralPath $cmdDir)) {
            New-Item -ItemType Directory -Path $cmdDir -Force | Out-Null
        }
        $batEsc = $Bat -replace '"', ''
        $urlEsc = $Url -replace '"', ''
        @"
@echo off
call "$batEsc" "$urlEsc"
"@ | Set-Content -LiteralPath $cmdPath -Encoding ASCII
    } elseif (Test-Path -LiteralPath $cmdPath) {
        Remove-Item -LiteralPath $cmdPath -Force -ErrorAction SilentlyContinue
    }
    $tr = "wscript.exe //nologo //B $Vbs"

    $null = Invoke-Schtasks @("/Delete", "/TN", $taskName, "/F")
    # Also refresh legacy task name used by older one-shot launchers.
    $null = Invoke-Schtasks @("/Delete", "/TN", "LaunchPartyRockChrome", "/F")

    $st = (Get-Date).AddMinutes(2).ToString("HH:mm")
    $created = Invoke-Schtasks @(
        "/Create", "/TN", $taskName, "/TR", $tr,
        "/SC", "ONCE", "/ST", $st, "/F", "/RU", $env:USERNAME, "/IT"
    )
    if ($created.Code -ne 0) {
        Write-Host "schtasks /Create failed (code $($created.Code)): $($created.Out.Trim())"
        Write-Host "fallback: Register-ScheduledTask InteractiveToken"
        $action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "//nologo //B `"$Vbs`""
        $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -Hidden
        Register-ScheduledTask -TaskName $taskName -Action $action -Principal $principal -Settings $settings -Force | Out-Null
    } else {
        Write-Host "schtasks /Create ok: $($created.Out.Trim())"
    }
    $ran = Invoke-Schtasks @("/Run", "/TN", $taskName)
    if ($ran.Code -ne 0) {
        Write-Host "schtasks /Run failed (code $($ran.Code)): $($ran.Out.Trim())"
        throw "JobHunterPartyRockChrome did not start"
    }
    Write-Host "schtasks /Run ok: $($ran.Out.Trim())"
} else {
    # On-demand path (interactive desktop). Refuse Session 0 so Recover/S4U
    # cannot spawn an invisible Chrome that answers CDP but has no login UI.
    try {
        $sid = [System.Diagnostics.Process]::GetCurrentProcess().SessionId
    } catch {
        $sid = 1
    }
    if ($sid -eq 0) {
        Write-Host "REFUSE: Session 0 cannot launch PartyRock Chrome (use /IT schtask)"
        exit 2
    }
    # AMD iGPU via Ensure-ChromeIgpuPreference (GpuPreference=1). No --disable-gpu.
    $argsList = @(
        "--user-data-dir=$UserData",
        "--remote-debugging-port=$CdpPort",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        $Url
    )
    Start-Process -FilePath $Chrome -ArgumentList $argsList
}

if ($NoWait) {
    Write-Host "CDP_LAUNCHED (NoWait - Python/tailor_resume polls CDP)"
    Write-Host "PROFILE: $UserData"
    exit 0
}

# Tight poll instead of a fixed 8s sleep. Generate paste starts as soon as CDP answers.
$deadline = (Get-Date).AddSeconds(12)
$cdpReady = $false
while ((Get-Date) -lt $deadline) {
    if (Test-Cdp) { $cdpReady = $true; break }
    Start-Sleep -Milliseconds 150
}
if ($cdpReady) {
    $after = @(Get-PartyRockChromeSessions)
    Write-Host "CDP_OK sessions=$($after -join ',')"
    if (($after | Where-Object { $_ -ne 0 }).Count -eq 0 -and $after.Count -gt 0) {
        Write-Host "CDP_WARN: Chrome still Session 0 only - interactive login (/IT) may be unavailable"
        exit 1
    }
} else {
    Write-Host "CDP_FAIL: http://127.0.0.1:$CdpPort/json/version not reachable"
    exit 1
}
Write-Host "PROFILE: $UserData"

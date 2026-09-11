# Run job-hunter dashboard on Windows native Python (port 8787, no portproxy hop).
#
# STATUS (2026-09-03): NOT PRODUCTION-READY - server.py imports fcntl, uses pgrep,
# Linux venv paths, and os.killpg. Preflight fails until those are ported.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\windows_run_dashboard.ps1 -PreflightOnly
#   powershell -ExecutionPolicy Bypass -File scripts\windows_run_dashboard.ps1
#
param(
    [int]$Port = 8787,
    [string]$Repo = "",
    [switch]$PreflightOnly,
    [switch]$SkipPreflight
)

$ErrorActionPreference = "Stop"

if (-not $Repo) {
    $Repo = Join-Path $env:USERPROFILE "job-hunter"
}

$VenvPy = Join-Path $Repo ".venv-win\Scripts\python.exe"
$SystemPy = "py"
$Server = Join-Path $Repo "dashboard\server.py"
$PasswordFile = Join-Path $Repo "logs\dashboard_password"
$EnvFile = Join-Path $Repo "logs\dashboard.env"
$LogDir = Join-Path $Repo "logs"
$SupervisedLog = Join-Path $LogDir "dashboard_windows_supervised.log"

function Write-Step([string]$Message) {
    $ts = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    Write-Host "[$ts] $Message"
}

function Test-PythonModule([string]$PyExe, [string]$Module) {
    & $PyExe -c "import $Module" 2>$null
    return ($LASTEXITCODE -eq 0)
}

function Invoke-Preflight {
    $blockers = @()
    $warnings = @()

    Write-Step "Preflight: Windows native dashboard at $Repo"

    if (-not (Test-Path -LiteralPath $Server)) {
        $blockers += "Missing dashboard/server.py at $Server"
    }

    # Hard blocker: fcntl is Unix-only; server.py imports it at module load.
    if (Test-Path -LiteralPath $VenvPy) {
        & $VenvPy -c "import fcntl" 2>$null
        if ($LASTEXITCODE -ne 0) {
            $blockers += "fcntl unavailable on Windows - server.py cannot import (needs porting: msvcrt/portalocker + run_guard)"
        }
        foreach ($mod in @("playwright", "bs4", "trafilatura", "bm25s")) {
            if (-not (Test-PythonModule $VenvPy $mod)) {
                $warnings += "Windows venv missing module: $mod (pip install -r requirements.txt; playwright install chromium)"
            }
        }
    } else {
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & $SystemPy -3.11 -c "pass" 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            $blockers += "No Python 3.11+ found (need py -3.11 or $VenvPy)"
        } else {
            & $SystemPy -3.11 -c "import fcntl" 2>$null | Out-Null
            if ($LASTEXITCODE -ne 0) {
                $blockers += "fcntl unavailable on Windows - server.py cannot import (needs porting: msvcrt/portalocker + run_guard)"
            }
        }
        $ErrorActionPreference = $prevEap
        $warnings += "No .venv-win - create with: py -3.11 -m venv .venv-win; .venv-win\Scripts\pip install -r requirements.txt"
    }

    if (-not (Test-Path -LiteralPath $PasswordFile)) {
        $blockers += "Missing logs\dashboard_password (required for 0.0.0.0 bind)"
    }

    $jobsDbWin = Join-Path $Repo "data\jobs.db"
    $jobsDbWsl = "\\wsl$\Ubuntu\home\yoges\job-hunter\data\jobs.db"
    if ((Test-Path -LiteralPath $jobsDbWin) -and (Test-Path -LiteralPath $jobsDbWsl)) {
        $winSize = (Get-Item -LiteralPath $jobsDbWin).Length
        $wslSize = (Get-Item -LiteralPath $jobsDbWsl).Length
        if ($winSize -ne $wslSize) {
            $warnings += "Dual-tree drift: C:\...\jobs.db=$winSize bytes vs WSL home=$wslSize bytes - unify before split migration"
        }
    }

    if (-not (Test-Path -LiteralPath (Join-Path $Repo ".venv\bin\python3"))) {
        $warnings += "Linux-style .venv\bin present but unusable on Windows - use .venv-win\Scripts\python.exe"
    }

    $warnings += "Discovery subprocesses use pgrep/killpg and .venv/bin/python3 - Discover/poll must stay WSL until ported"
    $warnings += "SQLite WAL on /mnt/c from WSL poll + Windows dashboard is fragile - prefer single-host DB"

    foreach ($w in $warnings) { Write-Host "WARN: $w" -ForegroundColor Yellow }
    foreach ($b in $blockers) { Write-Host "BLOCK: $b" -ForegroundColor Red }

    return @{
        Ok = ($blockers.Count -eq 0)
        Blockers = $blockers
        Warnings = $warnings
    }
}

$result = Invoke-Preflight
if ($PreflightOnly) {
    if ($result.Ok) { Write-Step "Preflight PASSED"; exit 0 }
    Write-Step "Preflight FAILED ($($result.Blockers.Count) blocker(s))"
    exit 1
}

if (-not $SkipPreflight -and -not $result.Ok) {
    Write-Step "Aborting - re-run with -PreflightOnly to see blockers. Code port required first."
    exit 1
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

$env:JOBHUNTER_DASHBOARD_HOST = "0.0.0.0"
$env:JOBHUNTER_DASHBOARD_PORT = "$Port"
$env:JOB_HUNTER_UI_LIFECYCLE = "0"
$env:JOBS_STORE = "sqlite"
Remove-Item Env:JOBS_JSON_EXPORT -ErrorAction SilentlyContinue

if (Test-Path -LiteralPath $EnvFile) {
    Get-Content -LiteralPath $EnvFile | ForEach-Object {
        if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
            Set-Item -Path "Env:$($Matches[1])" -Value $Matches[2]
        }
    }
}

if (-not (Test-Path -LiteralPath $VenvPy)) {
    throw "Windows venv not found at $VenvPy - run preflight guidance first"
}

$Py = $VenvPy
Write-Step "Starting dashboard on 0.0.0.0:$Port ($Py)"
Set-Location -LiteralPath $Repo

while ($true) {
    $line = "$(Get-Date -Format o) starting dashboard"
    Add-Content -Path $SupervisedLog -Value $line
    & $Py -u $Server *>> $SupervisedLog
    $rc = $LASTEXITCODE
    Add-Content -Path $SupervisedLog -Value "$(Get-Date -Format o) exited rc=$rc; restart in 10s"
    Start-Sleep -Seconds 10
}

# Relaunch PartyRock in the persistent Windows Chrome profile.
# Yogesh signed in 2026-09-02 - NEVER wipe this user-data-dir.
#
# Profile: C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock
# Chrome:  C:\Program Files\Google\Chrome\Application\chrome.exe
# URL:     https://partyrock.aws/  (or Testing/Real app via --test/--real)
# CDP:     :18800 (shared with WSL tailor_resume.py)
#
# Usage (elevated not required):
#   powershell -ExecutionPolicy Bypass -File scripts\open_partyrock_windows.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\open_partyrock_windows.ps1 -Real
# From WSL:
#   powershell.exe -ExecutionPolicy Bypass -File /mnt/c/Users/yoges/job-hunter/scripts/open_partyrock_windows.ps1

param(
    [switch]$Test,
    [switch]$Real,
    [string]$Url = ""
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

if (-not (Test-Path -LiteralPath $Chrome)) {
    Write-Error "Chrome not found: $Chrome"
}
if (-not (Test-Path -LiteralPath $UserData)) {
    Write-Error "PartyRock profile missing (do not recreate casually): $UserData"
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
                if ($py) {
                    $Url = (& python $cfg @modeArgs 2>$null | Select-Object -Last 1).Trim()
                }
            } catch { }
            if ($Url) { break }
        }
    }
}
if (-not $Url) {
    $Url = "https://partyrock.aws/"
}

Write-Host "Opening PartyRock (Windows Chrome + persistent profile)"
Write-Host "  chrome   = $Chrome"
Write-Host "  profile  = $UserData"
Write-Host "  cdp      = $CdpPort"
Write-Host "  url      = $Url"
Write-Host "  NEVER wipe $UserData - login cookies live here."

$argsList = @(
    "--user-data-dir=$UserData",
    "--remote-debugging-port=$CdpPort",
    "--no-first-run",
    "--no-default-browser-check",
    $Url
)

Start-Process -FilePath $Chrome -ArgumentList $argsList
Write-Host "PartyRock Chrome launched (shared login with WSL tailor)."

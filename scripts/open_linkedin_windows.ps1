# Opens LinkedIn login in persistent Windows Google Chrome (NOT CfT/WSLg).
# Profile: C:\Users\yoges\AppData\Local\JobHunter\ChromeLinkedInResolve
# CDP:     :18801 (Resolve ATS / WSL attach — localhost on Windows)
#
# Usage (at Windows console or via WSL):
#   powershell -ExecutionPolicy Bypass -File scripts\open_linkedin_windows.ps1
# From WSL:
#   powershell.exe -ExecutionPolicy Bypass -File /mnt/c/Users/yoges/job-hunter/scripts/open_linkedin_windows.ps1
#
# Remote SSH / elevated shells: schtasks /IT + open_linkedin_windows.bat so
# Chrome lands on the interactive desktop as the non-elevated user (DPAPI-safe).
# NEVER wipe ChromePartyRock (:18800) — separate profile.

param(
    [switch]$NoSchTask
)

$ErrorActionPreference = "Stop"

$Chrome = if ($env:JOB_HUNTER_LINKEDIN_CHROME_BROWSER) {
    $env:JOB_HUNTER_LINKEDIN_CHROME_BROWSER
} else {
    "C:\Program Files\Google\Chrome\Application\chrome.exe"
}

$UserData = if ($env:JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR) {
    $env:JOBHUNTER_LINKEDIN_CHROME_USER_DATA_DIR
} elseif ($env:JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE) {
    $env:JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE
} else {
    "C:\Users\yoges\AppData\Local\JobHunter\ChromeLinkedInResolve"
}

$CdpPort = if ($env:JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT) {
    [int]$env:JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT
} else {
    18801
}

$Url = "https://www.linkedin.com/login"
$Bat = Join-Path $PSScriptRoot "open_linkedin_windows.bat"
if (-not (Test-Path -LiteralPath $Bat)) {
    $Bat = "C:\Users\yoges\job-hunter\scripts\open_linkedin_windows.bat"
}
$taskName = "JobHunterLinkedInLogin"

function Invoke-Schtasks([string[]]$SchArgs) {
    # Do not splat into a var named $args — PowerShell reserves automatic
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
        $null = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/version" `
            -UseBasicParsing -TimeoutSec 2
        return $true
    } catch {
        return $false
    }
}

function Open-LinkedInLoginTabViaCdp {
    # Prefer CDP tab open so an elevated SSH/agent shell never Start-Process
    # chrome.exe (would inherit elevation / DPAPI mismatch).
    $encoded = [Uri]::EscapeDataString($Url)
    try {
        $null = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/new?$encoded" `
            -Method Put -UseBasicParsing -TimeoutSec 8
        return $true
    } catch {
        try {
            $null = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/new?$encoded" `
                -Method Get -UseBasicParsing -TimeoutSec 8
            return $true
        } catch {
            return $false
        }
    }
}

if (-not (Test-Path -LiteralPath $Chrome)) {
    Write-Error "Chrome not found: $Chrome"
}
if (-not (Test-Path -LiteralPath $UserData)) {
    New-Item -ItemType Directory -Path $UserData -Force | Out-Null
}

if (Test-Cdp) {
    Write-Host "CDP already on :$CdpPort - opening LinkedIn login tab via CDP"
    if (Open-LinkedInLoginTabViaCdp) {
        Write-Host "CDP_OK (tab)"
        Write-Host "PROFILE: $UserData"
        exit 0
    }
    Write-Host "CDP tab open failed - falling through to relaunch path"
}

Write-Host "Opening LinkedIn login (Windows Chrome + CDP)"
Write-Host "  chrome  = $Chrome"
Write-Host "  profile = $UserData"
Write-Host "  cdp     = $CdpPort"
Write-Host "  bat     = $Bat"
Write-Host "  NEVER wipe ChromePartyRock - separate profile."

$useSchTask = -not $NoSchTask

if ($useSchTask) {
    if (-not (Test-Path -LiteralPath $Bat)) {
        Write-Error "missing wrapper bat (needed so schtasks /TR has no Program Files): $Bat"
    }
    # /TR must be the bat only — quote-safe (mirrors open_partyrock_windows.ps1).
    $null = Invoke-Schtasks @("/Delete", "/TN", $taskName, "/F")
    $st = (Get-Date).AddMinutes(2).ToString("HH:mm")
    $created = Invoke-Schtasks @(
        "/Create", "/TN", $taskName, "/TR", $Bat,
        "/SC", "ONCE", "/ST", $st, "/F", "/RU", $env:USERNAME, "/IT"
    )
    if ($created.Code -ne 0) {
        Write-Host "schtasks /Create failed (code $($created.Code)): $($created.Out.Trim())"
        Write-Host "fallback: Register-ScheduledTask InteractiveToken"
        $action = New-ScheduledTaskAction -Execute $Bat
        $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $taskName -Action $action `
            -Principal $principal -Settings $settings -Force | Out-Null
    } else {
        Write-Host "schtasks /Create ok: $($created.Out.Trim())"
    }
    $ran = Invoke-Schtasks @("/Run", "/TN", $taskName)
    if ($ran.Code -ne 0) {
        Write-Host "schtasks /Run failed (code $($ran.Code)): $($ran.Out.Trim())"
        throw "JobHunterLinkedInLogin did not start"
    }
    Write-Host "schtasks /Run ok: $($ran.Out.Trim())"
} else {
    $argsList = @(
        "--user-data-dir=$UserData",
        "--remote-debugging-port=$CdpPort",
        "--no-first-run",
        "--no-default-browser-check",
        $Url
    )
    Start-Process -FilePath $Chrome -ArgumentList $argsList
}

$deadline = (Get-Date).AddSeconds(15)
$cdpReady = $false
while ((Get-Date) -lt $deadline) {
    if (Test-Cdp) { $cdpReady = $true; break }
    Start-Sleep -Milliseconds 250
}
if ($cdpReady) {
    Write-Host "CDP_OK"
} else {
    Write-Host "CDP_FAIL: http://127.0.0.1:$CdpPort/json/version not reachable"
    exit 1
}
Write-Host "PROFILE: $UserData"

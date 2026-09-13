# Opens LinkedIn login in persistent Windows Google Chrome (NOT CfT/WSLg).
# Profile: C:\Users\yoges\AppData\Local\JobHunter\ChromeLinkedInResolve
# CDP:     :18801 (Resolve ATS / WSL attach — localhost on Windows)
#
# Usage (at Windows console or via WSL):
#   powershell -ExecutionPolicy Bypass -File scripts\open_linkedin_windows.ps1
# From WSL:
#   powershell.exe -ExecutionPolicy Bypass -File /mnt/c/Users/yoges/job-hunter/scripts/open_linkedin_windows.ps1
#
# Remote SSH: uses schtasks /IT so Chrome opens on the interactive desktop.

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

if (-not (Test-Path -LiteralPath $Chrome)) {
    Write-Error "Chrome not found: $Chrome"
}
if (-not (Test-Path -LiteralPath $UserData)) {
    New-Item -ItemType Directory -Path $UserData -Force | Out-Null
}

$chromeArgs = "--user-data-dir=`"$UserData`" --remote-debugging-port=$CdpPort --no-first-run --no-default-browser-check $Url"

try {
    $null = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/version" -UseBasicParsing -TimeoutSec 2
    Write-Host "CDP already on :$CdpPort - opening LinkedIn login tab"
    Start-Process -FilePath $Chrome -ArgumentList @("--user-data-dir=$UserData", $Url)
    exit 0
} catch { }

Write-Host "Opening LinkedIn login (Windows Chrome + CDP)"
Write-Host "  chrome  = $Chrome"
Write-Host "  profile = $UserData"
Write-Host "  cdp     = $CdpPort"
Write-Host "  NEVER wipe ChromePartyRock - separate profile."

$taskName = "JobHunterLinkedInLogin"
$useSchTask = -not $NoSchTask

if ($useSchTask) {
    schtasks /Delete /TN $taskName /F 2>$null | Out-Null
    $tr = "`"$Chrome`" $chromeArgs"
    $null = schtasks /Create /TN $taskName /TR $tr /SC ONCE /ST 00:00 /F /RU $env:USERNAME /IT
    schtasks /Run /TN $taskName | Out-Null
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

Start-Sleep -Seconds 6
try {
    $null = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/version" -UseBasicParsing -TimeoutSec 5
    Write-Host "CDP_OK"
} catch {
    Write-Host "CDP_FAIL: $($_.Exception.Message)"
    exit 1
}
Write-Host "PROFILE: $UserData"

# Opens LinkedIn login in persistent Windows Google Chrome (NOT CfT/WSLg).
# Profile: C:\Users\yoges\AppData\Local\JobHunter\ChromeLinkedInResolve
# CDP:     :18801 (Resolve ATS / WSL attach — localhost on Windows)
#
# Usage (at Windows console or via WSL):
#   powershell -ExecutionPolicy Bypass -File scripts\open_linkedin_windows.ps1
# Desktop shortcut (headed, interactive session):
#   powershell -ExecutionPolicy Bypass -File scripts\open_linkedin_windows.ps1 -NoSchTask
# From WSL:
#   powershell.exe -ExecutionPolicy Bypass -File /mnt/c/Users/yoges/job-hunter/scripts/open_linkedin_windows.ps1
#
# Remote SSH / elevated shells: schtasks /IT + open_linkedin_windows.bat so
# Chrome lands on the interactive desktop as the non-elevated user (DPAPI-safe).
# Session 0 Chrome can answer CDP with no visible window — detect that and
# relaunch on the interactive desktop (never taskkill all chrome.exe).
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
$Vbs = Join-Path $PSScriptRoot "open_linkedin_windows.vbs"
if (-not (Test-Path -LiteralPath $Vbs)) {
    $Vbs = "C:\Users\yoges\job-hunter\scripts\open_linkedin_windows.vbs"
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

function Get-CdpPageTargets {
    try {
        $raw = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/list" `
            -UseBasicParsing -TimeoutSec 3
        $data = ConvertFrom-Json -InputObject $raw.Content
        if ($null -eq $data) { return @() }
        return @($data)
    } catch {
        return @()
    }
}

function Get-LinkedInPageTargets {
    return @(Get-CdpPageTargets | Where-Object {
        $_.type -eq 'page' -and $_.url -and ($_.url -match 'linkedin\.com')
    })
}

function Activate-CdpTarget([string]$Id) {
    if (-not $Id) { return $false }
    try {
        $null = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/activate/$Id" `
            -UseBasicParsing -TimeoutSec 5
        return $true
    } catch {
        return $false
    }
}

function Close-CdpTarget([string]$Id) {
    if (-not $Id) { return $false }
    try {
        $null = Invoke-WebRequest -Uri "http://127.0.0.1:$CdpPort/json/close/$Id" `
            -UseBasicParsing -TimeoutSec 5
        return $true
    } catch {
        return $false
    }
}

function Reuse-LinkedInSessionTab {
    # One LinkedIn tab only. Activate the useful one; close extras.
    $pages = @(Get-CdpPageTargets | Where-Object { $_.type -eq 'page' -and $_.id })
    $li = @(Get-LinkedInPageTargets)
    if ($li.Count -eq 0) { return $false }
    $keep = $li | Sort-Object {
        $u = ([string]$_.url).ToLower()
        if ($u -match '/jobs/(view|collections|search)') { 1 }
        elseif ($u -match '/feed') { 2 }
        elseif ($u -match '/login|/checkpoint|/uas/login|authwall') { 3 }
        else { 4 }
    } | Select-Object -First 1
    [void](Activate-CdpTarget ([string]$keep.id))
    $remaining = $pages.Count
    foreach ($p in $li) {
        if ([string]$p.id -eq [string]$keep.id) { continue }
        if ($remaining -le 1) { break }
        if (Close-CdpTarget ([string]$p.id)) { $remaining-- }
    }
    return $true
}

function Open-LinkedInLoginTabViaCdp {
    # Last resort: only when no LinkedIn tab exists. Prefer reuse.
    if (Reuse-LinkedInSessionTab) { return $true }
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

function Get-CurrentSessionId {
    try {
        return [int][System.Diagnostics.Process]::GetCurrentProcess().SessionId
    } catch {
        return 1
    }
}

function Get-LinkedInChromeSessions {
    $sessions = @()
    Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        $cmd = $_.CommandLine
        if (-not $cmd) { return }
        if ($cmd -match 'ChromeLinkedInResolve' -or $cmd -match "remote-debugging-port=$CdpPort") {
            $sessions += [int]$_.SessionId
        }
    }
    return @($sessions | Select-Object -Unique)
}

function Stop-LinkedInChrome {
    # Only this profile — never taskkill all chrome.exe, never PartyRock.
    Write-Host "Stopping LinkedIn Resolve Chrome (Session 0 / stale CDP)..."
    Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        $cmd = $_.CommandLine
        if (-not $cmd) { return }
        if ($cmd -match 'ChromeLinkedInResolve') {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
    }
    $deadline = (Get-Date).AddSeconds(15)
    while ((Get-Date) -lt $deadline) {
        $left = @(Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" -ErrorAction SilentlyContinue | Where-Object {
            $_.CommandLine -and ($_.CommandLine -match 'ChromeLinkedInResolve')
        })
        if ($left.Count -eq 0 -and -not (Test-Cdp)) { break }
        Start-Sleep -Milliseconds 400
    }
}

function Show-LinkedInChromeWindow {
    # Restore / foreground existing headed windows for this profile only.
    if (-not ("JobHunterWin32Focus" -as [type])) {
        Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class JobHunterWin32Focus {
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
}
"@
    }
    $shown = $false
    Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        $cmd = $_.CommandLine
        if (-not $cmd) { return }
        if ($cmd -notmatch 'ChromeLinkedInResolve') { return }
        if ($cmd -match '--type=') { return }
        try {
            $proc = Get-Process -Id $_.ProcessId -ErrorAction Stop
        } catch { return }
        $hwnd = $proc.MainWindowHandle
        if ($hwnd -eq [IntPtr]::Zero) { return }
        if ([JobHunterWin32Focus]::IsIconic($hwnd)) {
            [void][JobHunterWin32Focus]::ShowWindow($hwnd, 9)
        } else {
            [void][JobHunterWin32Focus]::ShowWindow($hwnd, 5)
        }
        [void][JobHunterWin32Focus]::SetForegroundWindow($hwnd)
        $shown = $true
    }
    return $shown
}

if (-not (Test-Path -LiteralPath $Chrome)) {
    Write-Error "Chrome not found: $Chrome"
}
if (-not (Test-Path -LiteralPath $UserData)) {
    New-Item -ItemType Directory -Path $UserData -Force | Out-Null
}

$sessions = @(Get-LinkedInChromeSessions)
$cdpUp = Test-Cdp
$session0Only = $false
if ($sessions.Count -gt 0) {
    $session0Only = ($sessions | Where-Object { $_ -ne 0 }).Count -eq 0
}

if ($cdpUp -and $session0Only) {
    Write-Host "CDP :$CdpPort is up but Chrome is Session 0 only ($($sessions -join ',')) - invisible on interactive desktop. Relaunching."
    Stop-LinkedInChrome
    $cdpUp = $false
    $sessions = @()
}

if ($cdpUp) {
    Write-Host "CDP already on :$CdpPort (sessions=$($sessions -join ',')) - reuse existing LinkedIn tab"
    [void](Show-LinkedInChromeWindow)
    if (Reuse-LinkedInSessionTab) {
        Write-Host "CDP_OK reused existing LinkedIn tab (no new tab)"
        Write-Host "PROFILE: $UserData"
        exit 0
    }
    # Chrome is up but has no LinkedIn tab yet — open one via CDP only.
    if (Open-LinkedInLoginTabViaCdp) {
        if ((Get-CurrentSessionId) -eq 0) {
            Write-Host "CDP_OK (tab; window may stay invisible until desktop relaunch)"
        } else {
            Write-Host "CDP_OK"
        }
        Write-Host "PROFILE: $UserData"
        exit 0
    }
    Write-Host "CDP tab reuse/open failed - falling through to relaunch path"
    $cdpUp = $false
}

Write-Host "Opening LinkedIn login (Windows Chrome + CDP)"
Write-Host "  chrome  = $Chrome"
Write-Host "  profile = $UserData"
Write-Host "  cdp     = $CdpPort"
Write-Host "  bat     = $Bat"
Write-Host "  NEVER wipe ChromePartyRock - separate profile."

$useSchTask = -not $NoSchTask

if ($useSchTask) {
    if (-not (Test-Path -LiteralPath $Vbs)) {
        Write-Error "missing wrapper vbs (hidden schtasks /TR; bat still launches Chrome): $Vbs"
    }
    # /TR is wscript + vbs (no console). Path has no spaces.
    $tr = "wscript.exe //nologo //B $Vbs"
    $null = Invoke-Schtasks @("/Delete", "/TN", $taskName, "/F")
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
    try {
        $sid = [System.Diagnostics.Process]::GetCurrentProcess().SessionId
    } catch {
        $sid = 1
    }
    if ($sid -eq 0) {
        Write-Host "REFUSE: Session 0 cannot launch LinkedIn resolve Chrome (use /IT schtask)"
        exit 2
    }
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
    $after = @(Get-LinkedInChromeSessions)
    Write-Host "CDP_OK sessions=$($after -join ',')"
    [void](Show-LinkedInChromeWindow)
    if (($after | Where-Object { $_ -ne 0 }).Count -eq 0 -and $after.Count -gt 0) {
        Write-Host "CDP_WARN: Chrome still Session 0 only - interactive login (/IT) may be unavailable"
        exit 1
    }
} else {
    Write-Host "CDP_FAIL: http://127.0.0.1:$CdpPort/json/version not reachable"
    exit 1
}
Write-Host "PROFILE: $UserData"

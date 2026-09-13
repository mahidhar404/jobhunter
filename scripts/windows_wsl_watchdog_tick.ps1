# GUARD: JobHunterWSLWatchdog is DISABLED. Prod is Windows JobHunterNativeStart.
# Do not enable this task unless rolling back to WSL (see TOOLS.md).
# Windows-side dashboard watchdog tick (Task Scheduler every ~10m).
# 1) Ensure WSL is running (Stopped → start distro)
# 2) Probe http://127.0.0.1:8787 through Windows portproxy (not WSL localhost)
# 3) On fail or WSL IP drift: refresh dashboard + LinkedIn CDP portproxy
# 4) WSL keepalive tick (systemd or supervised restart)
param(
    [int]$Port = 8787
)

$ErrorActionPreference = 'Continue'
$Log = Join-Path $env:USERPROFILE 'jobhunter_wsl_watchdog.log'
$Repo = Join-Path $env:USERPROFILE 'job-hunter'
$Distro = if ($env:JOBHUNTER_WSL_DISTRO) { $env:JOBHUNTER_WSL_DISTRO } else { 'Ubuntu' }
$PortProxyDash = Join-Path $Repo 'scripts\windows_portproxy_dashboard.ps1'
$PortProxyLinkedIn = Join-Path $Repo 'scripts\windows_portproxy_linkedin_cdp.ps1'
$WslTick = '/home/yoges/job-hunter/scripts/wsl_keepalive_tick.sh'

function Write-WatchdogLog([string]$Message) {
    $ts = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    $line = "$ts $Message"
    $targets = @($Log, (Join-Path $env:TEMP 'jobhunter_wsl_watchdog_tick.log'))
    foreach ($path in $targets) {
        try {
            Add-Content -Path $path -Value $line -ErrorAction Stop
            return
        } catch {
            continue
        }
    }
}

function Get-WslState {
    param([string]$Name)
    $raw = (wsl.exe -l -v 2>$null | Out-String)
    if ($raw -match "(?m)^\s*\*?\s*$([regex]::Escape($Name))\s+(\S+)") {
        return $Matches[1].Trim()
    }
    return 'Unknown'
}

function Ensure-WslRunning {
    param([string]$Name)
    $state = Get-WslState -Name $Name
    $wasStopped = $false
    if ($state -eq 'Stopped') {
        $wasStopped = $true
        Write-WatchdogLog "WSL $Name is Stopped - starting"
        wsl.exe -d $Name -u yoges -- true 2>$null | Out-Null
        Start-Sleep -Seconds 3
        $state = Get-WslState -Name $Name
        Write-WatchdogLog "WSL $Name state after start: $state"
    }
    return @{ State = $state; WasStopped = $wasStopped }
}

function Get-WslIp {
    param([string]$Name)
    $ip = (wsl.exe -d $Name hostname -I 2>$null).Trim().Split(' ')[0]
    if ($ip -match '^\d+\.\d+\.\d+\.\d+$') { return $ip }
    return $null
}

function Get-PortproxyTarget {
    param([int]$ListenPort)
    $show = (netsh interface portproxy show all 2>$null | Out-String)
    if ($show -match "(?m)0\.0\.0\.0\s+$ListenPort\s+(\d+\.\d+\.\d+\.\d+)\s+$ListenPort") {
        return $Matches[1]
    }
    return $null
}

function Get-BuildHttpCode {
    param([int]$ListenPort)
    $raw = & curl.exe -sf -o NUL -w '%{http_code}' --max-time 8 "http://127.0.0.1:${ListenPort}/api/build" 2>$null
    if (-not $raw) { return '000' }
    return ([string]$raw).Trim()
}

function Refresh-PortProxies {
    if (Test-Path -LiteralPath $PortProxyDash) {
        try {
            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $PortProxyDash 2>&1 |
                ForEach-Object { Write-WatchdogLog ("portproxy-dash: " + $_) }
        } catch {
            Write-WatchdogLog ('portproxy-dash error: ' + $_.Exception.Message)
        }
    }
    if (Test-Path -LiteralPath $PortProxyLinkedIn) {
        try {
            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $PortProxyLinkedIn 2>&1 |
                ForEach-Object { Write-WatchdogLog ("portproxy-linkedin: " + $_) }
        } catch {
            Write-WatchdogLog ('portproxy-linkedin error: ' + $_.Exception.Message)
        }
    }
}

$nativeFlag = Join-Path $Repo 'logs\NATIVE_WINDOWS_BIND'
if (Test-Path -LiteralPath $nativeFlag) {
    Write-WatchdogLog 'native Windows bind flag set - skip portproxy refresh and WSL tick'
    $code = Get-BuildHttpCode -ListenPort $Port
    Write-WatchdogLog "Windows /api/build=$code (native bind)"
    exit 0
}

$wslBoot = Ensure-WslRunning -Name $Distro
$wslState = $wslBoot.State
$wslIp = Get-WslIp -Name $Distro
$proxyTarget = Get-PortproxyTarget -ListenPort $Port
$needsProxyRefresh = $false
if ($wslBoot.WasStopped) {
    Write-WatchdogLog "WSL was Stopped - proactive portproxy refresh"
    $needsProxyRefresh = $true
}
if ($wslIp -and $proxyTarget -and $wslIp -ne $proxyTarget) {
    Write-WatchdogLog "WSL IP drift: proxy=$proxyTarget wsl=$wslIp - refreshing portproxy"
    $needsProxyRefresh = $true
}
if (-not $proxyTarget -and $wslIp) {
    Write-WatchdogLog "portproxy missing for :$Port - refreshing"
    $needsProxyRefresh = $true
}
if ($needsProxyRefresh) {
    Refresh-PortProxies
    Start-Sleep -Seconds 2
}

$code = Get-BuildHttpCode -ListenPort $Port
if ($code -ne '200') {
    Write-WatchdogLog "Windows /api/build=$code (wsl=$wslState ip=$wslIp) - refreshing portproxy"
    Refresh-PortProxies
    Start-Sleep -Seconds 2
    $code = Get-BuildHttpCode -ListenPort $Port
    Write-WatchdogLog "after portproxy /api/build=$code"
} else {
    Write-WatchdogLog "Windows dashboard ok (wsl=$wslState ip=$wslIp)"
}

try {
    & wsl.exe -d $Distro -u yoges -- $WslTick 2>&1 | ForEach-Object { Write-WatchdogLog ('wsl: ' + $_) }
} catch {
    Write-WatchdogLog ('wsl tick error: ' + $_.Exception.Message)
}
exit 0

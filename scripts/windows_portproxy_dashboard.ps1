# Refresh Windows portproxy so LAN/Tailscale clients reach WSL dashboard on :8787.
# Run elevated once after WSL reboot (WSL IP changes):
#   powershell -ExecutionPolicy Bypass -File scripts\windows_portproxy_dashboard.ps1
param(
    [int]$Port = 8787
)

$ErrorActionPreference = "Stop"

$Distro = if ($env:JOBHUNTER_WSL_DISTRO) { $env:JOBHUNTER_WSL_DISTRO } else { "Ubuntu" }

$wslIp = (wsl -d $Distro hostname -I).Trim().Split(" ")[0]
if (-not $wslIp -or $wslIp -notmatch '^\d+\.\d+\.\d+\.\d+$') {
    throw "Could not resolve WSL IP - is $Distro running?"
}

Write-Host "[*] WSL IP: $wslIp  port: $Port"

# Remove every stale v4tov4 rule for this listen port (wrong WSL IP or legacy binds).
$show = (netsh interface portproxy show all 2>$null | Out-String)
foreach ($line in ($show -split "`n")) {
    if ($line -match '^\s*(\S+)\s+' + $Port + '\s+(\S+)\s+' + $Port + '\s*$') {
        $listenAddr = $Matches[1]
        netsh interface portproxy delete v4tov4 listenport=$Port listenaddress=$listenAddr 2>$null | Out-Null
        Write-Host "[*] removed stale portproxy ${listenAddr}:$Port"
    }
}

# 0.0.0.0 covers LAN + loopback + Tailscale-forwarded Windows binds.
netsh interface portproxy add v4tov4 listenport=$Port listenaddress=0.0.0.0 connectport=$Port connectaddress=$wslIp | Out-Null

$rule = Get-NetFirewallRule -DisplayName "JobHunter Dashboard $Port" -ErrorAction SilentlyContinue
if (-not $rule) {
    New-NetFirewallRule -DisplayName "JobHunter Dashboard $Port" `
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port | Out-Null
    Write-Host "[+] Firewall rule created."
} else {
    Write-Host "[+] Firewall rule already present."
}

$stateDir = Join-Path $env:USERPROFILE "job-hunter\logs"
New-Item -ItemType Directory -Force -Path $stateDir | Out-Null
$stateFile = Join-Path $stateDir "wsl_ip.state"
Set-Content -LiteralPath $stateFile -Value $wslIp -NoNewline

Write-Host "[+] portproxy 0.0.0.0:$Port -> ${wslIp}:$Port"
netsh interface portproxy show all

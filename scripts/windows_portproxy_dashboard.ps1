# Refresh Windows portproxy so LAN clients reach WSL dashboard on :8787.
# Run elevated once after WSL reboot (WSL IP changes):
#   powershell -ExecutionPolicy Bypass -File scripts\windows_portproxy_dashboard.ps1
param(
    [int]$Port = 8787
)

$ErrorActionPreference = "Stop"

$wslIp = (wsl -d Ubuntu hostname -I).Trim().Split(" ")[0]
if (-not $wslIp) {
    throw "Could not resolve WSL IP — is Ubuntu running?"
}

Write-Host "[*] WSL IP: $wslIp  port: $Port"

netsh interface portproxy delete v4tov4 listenport=$Port listenaddress=0.0.0.0 2>$null | Out-Null
netsh interface portproxy add v4tov4 listenport=$Port listenaddress=0.0.0.0 connectport=$Port connectaddress=$wslIp | Out-Null

$rule = Get-NetFirewallRule -DisplayName "JobHunter Dashboard $Port" -ErrorAction SilentlyContinue
if (-not $rule) {
    New-NetFirewallRule -DisplayName "JobHunter Dashboard $Port" `
        -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port | Out-Null
    Write-Host "[+] Firewall rule created."
} else {
    Write-Host "[+] Firewall rule already present."
}

Write-Host "[+] portproxy 0.0.0.0:$Port -> ${wslIp}:$Port"
netsh interface portproxy show all

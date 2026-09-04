# Forward WSL → Windows localhost LinkedIn resolve CDP (:18801).
# Listen on the WSL vEthernet host IP only (172.17.x.1) — NOT 0.0.0.0, which
# steals :18801 on all interfaces and breaks Chrome CDP bind.
# Run elevated once after reboot or when WSL host IP changes:
#   powershell -ExecutionPolicy Bypass -File scripts\windows_portproxy_linkedin_cdp.ps1
param(
    [int]$Port = 0
)

$ErrorActionPreference = "Stop"

if ($Port -le 0) {
    $Port = if ($env:JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT) {
        [int]$env:JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT
    } else {
        18801
    }
}

$Distro = if ($env:JOBHUNTER_WSL_DISTRO) { $env:JOBHUNTER_WSL_DISTRO } else { "Ubuntu" }

function Get-WslHostIp {
    param([string]$DistroName)
    $route = (wsl -d $DistroName ip -4 route show default 2>$null | Out-String).Trim()
    if ($route -match 'default via (\S+)') {
        return $Matches[1]
    }
    $wslIp = (wsl -d $DistroName hostname -I 2>$null).Trim().Split(" ")[0]
    if ($wslIp -match '^(\d+\.\d+\.\d+)\.\d+$') {
        return "$($Matches[1]).1"
    }
    return $null
}

$listenIp = Get-WslHostIp -DistroName $Distro
if (-not $listenIp) {
    throw "Could not resolve WSL host IP (try: wsl ip route show default)"
}

Write-Host "[*] WSL host IP: $listenIp  port: $Port  (Chrome CDP on 127.0.0.1:$Port)"

# Remove legacy 0.0.0.0 rule that stole the port from Chrome.
netsh interface portproxy delete v4tov4 listenport=$Port listenaddress=0.0.0.0 2>$null | Out-Null
netsh interface portproxy delete v4tov4 listenport=$Port listenaddress=$listenIp 2>$null | Out-Null
netsh interface portproxy add v4tov4 listenport=$Port listenaddress=$listenIp connectport=$Port connectaddress=127.0.0.1 | Out-Null

netsh advfirewall firewall delete rule name="JobHunter LinkedIn CDP $Port" 2>$null | Out-Null
netsh advfirewall firewall add rule name="JobHunter LinkedIn CDP $Port" dir=in action=allow protocol=TCP localport=$Port | Out-Null

Write-Host "[+] portproxy ${listenIp}:$Port -> 127.0.0.1:$Port + firewall allow"
netsh interface portproxy show all

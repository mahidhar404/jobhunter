# windows_enable_cursor_ssh.ps1 - grant Mac passwordless SSH to this Windows PC
# 1) Copy this file to the Windows machine (Desktop is fine).
# 2) Right-click - Run with PowerShell as Administrator
#    OR open elevated PowerShell and run:
#    Set-ExecutionPolicy Bypass -Scope Process; .\windows_enable_cursor_ssh.ps1
# Optional: -Username yoges   (defaults to console session user / yoges)

#Requires -Version 5.1
param(
    [Parameter(Mandatory = $false)]
    [string]$Username
)

$ErrorActionPreference = "Stop"

# --- Embedded Mac public key (ed25519) - never embed the private key ---
$MacPublicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFOAG8RB/qT1El1/q7gnIh3nBirM2P3niI1eh5c8q44/ jobhunter-mac-to-win-scout"

function Test-IsAdministrator {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($id)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-ConsoleUsername {
    # Prefer interactive console session over elevated Admin profile.
    try {
        $q = query user 2>$null
        if ($q) {
            foreach ($line in $q) {
                if ($line -match '^\s*>?\s*(\S+)\s+.*\s+(Active|active)\b') {
                    return $Matches[1].TrimStart('>')
                }
            }
            # Fallback: first non-header username column
            foreach ($line in $q) {
                if ($line -match 'USERNAME' ) { continue }
                if ($line -match '^\s*>?\s*(\S+)') {
                    return $Matches[1].TrimStart('>')
                }
            }
        }
    } catch { }

    try {
        $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue
        if ($cs -and $cs.UserName) {
            # DOMAIN\user or COMPUTER\user
            $parts = $cs.UserName -split '\\'
            return $parts[-1]
        }
    } catch { }

    if ($env:SUDO_USER) { return $env:SUDO_USER }

    # Common account on this machine family
    foreach ($candidate in @("yoges", "Yoges")) {
        $p = Join-Path $env:SystemDrive "Users\$candidate"
        if (Test-Path $p) { return $candidate }
    }

    # Last resort: whoami without domain (may be Admin when elevated)
    $who = $env:USERNAME
    if ($who -and $who -notmatch '^(Administrator|SYSTEM)$') {
        return $who
    }
    return $null
}

function Ensure-OpenSSHServer {
    Write-Host "[*] Checking OpenSSH Server..."
    $cap = Get-WindowsCapability -Online | Where-Object { $_.Name -like 'OpenSSH.Server*' } | Select-Object -First 1
    if (-not $cap) {
        Write-Host "[!] OpenSSH.Server capability not found via Get-WindowsCapability; trying Optional Feature..."
        $feat = Get-WindowsOptionalFeature -Online -FeatureName OpenSSH*Server* -ErrorAction SilentlyContinue
        if ($feat -and $feat.State -ne "Enabled") {
            Enable-WindowsOptionalFeature -Online -FeatureName $feat.FeatureName -All -NoRestart | Out-Null
        }
    } elseif ($cap.State -ne "Installed") {
        Write-Host "[*] Installing $($cap.Name)..."
        Add-WindowsCapability -Online -Name $cap.Name | Out-Null
    } else {
        Write-Host "[+] OpenSSH Server already installed."
    }

    $svc = Get-Service -Name sshd -ErrorAction SilentlyContinue
    if (-not $svc) {
        throw "sshd service not found after OpenSSH install. Reboot and re-run this script."
    }
    if ($svc.StartType -ne "Automatic") {
        Set-Service -Name sshd -StartupType Automatic
        Write-Host "[+] sshd StartupType set to Automatic."
    }
    if ($svc.Status -ne "Running") {
        Start-Service sshd
        Write-Host "[+] sshd started."
    } else {
        Write-Host "[+] sshd already running."
    }

    # ssh-agent is helpful but optional
    $agent = Get-Service -Name ssh-agent -ErrorAction SilentlyContinue
    if ($agent) {
        if ($agent.StartType -eq "Disabled") {
            Set-Service -Name ssh-agent -StartupType Manual -ErrorAction SilentlyContinue
        }
    }
}

function Ensure-FirewallSsh {
    Write-Host "[*] Ensuring firewall allows TCP 22..."
    $existing = Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object {
        $_.DisplayName -match 'OpenSSH|SSH' -and $_.Enabled -eq "True" -and $_.Direction -eq "Inbound"
    }
    if ($existing) {
        Write-Host "[+] Firewall rule for SSH already present."
        return
    }
    # Built-in rule name used by OpenSSH capability
    $builtin = Get-NetFirewallRule -Name "OpenSSH-Server-In-TCP" -ErrorAction SilentlyContinue
    if ($builtin) {
        Enable-NetFirewallRule -Name "OpenSSH-Server-In-TCP"
        Write-Host "[+] Enabled built-in OpenSSH-Server-In-TCP rule."
        return
    }
    New-NetFirewallRule -Name "OpenSSH-Server-In-TCP-JobHunter" `
        -DisplayName "OpenSSH Server (sshd) JobHunter" `
        -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 | Out-Null
    Write-Host "[+] Created firewall allow rule for TCP 22."
}

function Ensure-PubkeyAuth {
    $cfgPath = "C:\ProgramData\ssh\sshd_config"
    if (-not (Test-Path $cfgPath)) {
        throw "sshd_config not found at $cfgPath"
    }
    Write-Host "[*] Ensuring PubkeyAuthentication yes in sshd_config..."
    $raw = Get-Content -Path $cfgPath -Raw
    $changed = $false

    if ($raw -match '(?m)^\s*#?\s*PubkeyAuthentication\s+\S+') {
        $new = [regex]::Replace($raw, '(?m)^\s*#?\s*PubkeyAuthentication\s+\S+', 'PubkeyAuthentication yes')
        if ($new -ne $raw) {
            $raw = $new
            $changed = $true
        }
    } else {
        $raw = $raw.TrimEnd() + "`r`nPubkeyAuthentication yes`r`n"
        $changed = $true
    }

    if ($changed) {
        Copy-Item -Path $cfgPath -Destination "$cfgPath.bak.$(Get-Date -Format 'yyyyMMddHHmmss')" -Force
        Set-Content -Path $cfgPath -Value $raw -Encoding ascii -NoNewline
        Write-Host "[+] Updated sshd_config (backup created)."
        Restart-Service sshd
        Write-Host "[+] sshd restarted."
    } else {
        Write-Host "[+] PubkeyAuthentication already yes."
    }
}

function Resolve-TargetUser {
    param([string]$Requested)

    if ($Requested) {
        $u = $Requested.Trim()
        if ($u -match '\\') { $u = ($u -split '\\')[-1] }
        return $u
    }

    $detected = Get-ConsoleUsername
    if ($detected) {
        Write-Host "[*] Detected console user: $detected"
        return $detected
    }

    throw "Could not detect interactive user. Re-run with -Username yoges (or your Windows login name)."
}

function Get-UserProfilePath {
    param([string]$User)

    $profilePath = Join-Path $env:SystemDrive "Users\$User"
    if (Test-Path $profilePath) { return $profilePath }

    # Try SID lookup via local account
    try {
        $acct = New-Object System.Security.Principal.NTAccount($User)
        $sid = $acct.Translate([System.Security.Principal.SecurityIdentifier])
        $prof = Get-CimInstance Win32_UserProfile | Where-Object { $_.SID -eq $sid.Value -and $_.LocalPath }
        if ($prof) { return $prof.LocalPath }
    } catch { }

    throw "Profile path not found for user '$User'. Expected $profilePath"
}

function Test-UserIsLocalAdmin {
    param([string]$User)
    try {
        $group = [ADSI]"WinNT://./Administrators,group"
        $members = @($group.Invoke("Members")) | ForEach-Object {
            $_.GetType().InvokeMember("Name", "GetProperty", $null, $_, $null)
        }
        return $members -contains $User
    } catch {
        # Fallback: check well-known Administrators group via whoami /groups for that user is hard elevated;
        # assume true if profile is under Users and net localgroup lists them.
        try {
            $out = net localgroup Administrators 2>$null
            return ($out -match ("(?i)^\s*" + [regex]::Escape($User) + "\s*$"))
        } catch {
            return $false
        }
    }
}

function Set-UserAuthorizedKeysAcl {
    param(
        [string]$SshDir,
        [string]$KeysFile,
        [string]$User
    )
    # Per Microsoft OpenSSH docs: remove inheritance; user + SYSTEM + Administrators
    icacls $SshDir /inheritance:r | Out-Null
    icacls $SshDir /grant:r "${User}:(F)" | Out-Null
    icacls $SshDir /grant:r "SYSTEM:(F)" | Out-Null
    icacls $SshDir /grant:r "Administrators:(F)" | Out-Null

    icacls $KeysFile /inheritance:r | Out-Null
    icacls $KeysFile /grant:r "${User}:(F)" | Out-Null
    icacls $KeysFile /grant:r "SYSTEM:(F)" | Out-Null
    icacls $KeysFile /grant:r "Administrators:(F)" | Out-Null
}

function Set-AdministratorsAuthorizedKeysAcl {
    param([string]$KeysFile)
    # SYSTEM + Administrators only (required for admin users on Windows OpenSSH)
    icacls $KeysFile /inheritance:r | Out-Null
    icacls $KeysFile /grant:r "SYSTEM:(F)" | Out-Null
    icacls $KeysFile /grant:r "Administrators:(F)" | Out-Null
}

function Add-KeyIfMissing {
    param(
        [string]$KeysFile,
        [string]$PublicKey
    )
    $keyNorm = $PublicKey.Trim()
    if (-not (Test-Path $KeysFile)) {
        # UTF8 no BOM preferred for authorized_keys
        [System.IO.File]::WriteAllText($KeysFile, $keyNorm + "`n", (New-Object System.Text.UTF8Encoding $false))
        Write-Host "[+] Created $KeysFile"
        return $true
    }
    $existing = Get-Content -Path $KeysFile -ErrorAction SilentlyContinue
    foreach ($line in $existing) {
        if (($line.Trim()) -eq $keyNorm) {
            Write-Host "[+] Key already present in $KeysFile (skip)."
            return $false
        }
    }
    Add-Content -Path $KeysFile -Value $keyNorm -Encoding utf8
    Write-Host "[+] Appended key to $KeysFile"
    return $true
}

function Get-LanIPv4Addresses {
    $addrs = @()
    try {
        $addrs = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object {
                $_.IPAddress -notlike '127.*' -and
                $_.PrefixOrigin -ne "WellKnown" -and
                $_.AddressState -eq "Preferred"
            } |
            Select-Object -ExpandProperty IPAddress -Unique
    } catch { }
    if (-not $addrs -or $addrs.Count -eq 0) {
        $addrs = ipconfig |
            Select-String 'IPv4 Address' |
            ForEach-Object { ($_ -split ':')[-1].Trim() } |
            Where-Object { $_ -and $_ -notlike '127.*' }
    }
    return @($addrs)
}

# ===================== main =====================

Write-Host ""
Write-Host "=== Enable Cursor / Mac passwordless SSH ==="
Write-Host ""

if (-not (Test-IsAdministrator)) {
    Write-Host "ERROR: This script must be Run as Administrator."
    Write-Host "Right-click PowerShell - Run as administrator, then:"
    Write-Host "  Set-ExecutionPolicy Bypass -Scope Process; .\windows_enable_cursor_ssh.ps1"
    exit 1
}

$targetUser = Resolve-TargetUser -Requested $Username
$profilePath = Get-UserProfilePath -User $targetUser
Write-Host "[*] Target user : $targetUser"
Write-Host "[*] Profile path: $profilePath"

Ensure-OpenSSHServer
Ensure-FirewallSsh
Ensure-PubkeyAuth

$sshDir = Join-Path $profilePath ".ssh"
$authKeys = Join-Path $sshDir "authorized_keys"

if (-not (Test-Path $sshDir)) {
    New-Item -ItemType Directory -Path $sshDir -Force | Out-Null
    Write-Host "[+] Created $sshDir"
}

Add-KeyIfMissing -KeysFile $authKeys -PublicKey $MacPublicKey | Out-Null
Set-UserAuthorizedKeysAcl -SshDir $sshDir -KeysFile $authKeys -User $targetUser
Write-Host "[+] ACL fixed for user .ssh / authorized_keys"

$isAdmin = Test-UserIsLocalAdmin -User $targetUser
if ($isAdmin) {
    Write-Host "[*] User is in Administrators - installing administrators_authorized_keys (Windows OpenSSH requirement)..."
    $adminKeysDir = "C:\ProgramData\ssh"
    if (-not (Test-Path $adminKeysDir)) {
        New-Item -ItemType Directory -Path $adminKeysDir -Force | Out-Null
    }
    $adminKeys = Join-Path $adminKeysDir "administrators_authorized_keys"
    Add-KeyIfMissing -KeysFile $adminKeys -PublicKey $MacPublicKey | Out-Null
    Set-AdministratorsAuthorizedKeysAcl -KeysFile $adminKeys
    Write-Host "[+] ACL fixed for administrators_authorized_keys (SYSTEM + Administrators only)"
} else {
    Write-Host "[*] User is not in Administrators - user authorized_keys is sufficient."
}

# Restart sshd once more so key/ACL changes are picked up cleanly
Restart-Service sshd -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

$ips = Get-LanIPv4Addresses
Write-Host ""
Write-Host "=== Done (password auth left enabled; no passwords printed) ==="
Write-Host "LAN IPv4 address(es):"
if ($ips.Count -eq 0) {
    Write-Host "  (could not detect - check ipconfig on Windows)"
} else {
    foreach ($ip in $ips) { Write-Host "  $ip" }
}

$preferred = $ips | Where-Object { $_ -like '10.*' } | Select-Object -First 1
if (-not $preferred) { $preferred = $ips | Select-Object -First 1 }
if (-not $preferred) { $preferred = "10.0.0.110" }

Write-Host ""
Write-Host "On the Mac, test with:"
Write-Host "  ssh -i ~/.ssh/jobhunter_win ${targetUser}@${preferred}"
Write-Host ""
Write-Host "If that IP is wrong, substitute the LAN address printed above."
Write-Host ""

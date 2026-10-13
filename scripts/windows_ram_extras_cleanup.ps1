# windows_ram_extras_cleanup.ps1 — Quit non-job-hunter RAM extras and tone down startups (SPIDERMAN).
# Idempotent. Unattended default does NOT touch Defender.
#
# NEVER (leave running / do not change startup):
#   AMD iGPU / hybrid / External Events: atieclxx, atiesrxx, amdfendrsr, AMD External Events
#   Utility, AMD Crash Defender, any Radeon/iGPU service (desktop uses Radeon 610M).
#   NVIDIA NVDisplay.Container (4070 still present).
#   JobHunter poll/worker/dashboard / NativeStart / dedicated JH Chromes.
#   Tailscale, AnyDesk, Chrome Remote Desktop (chromoting / remoting_host).
#   DWM, Explorer, Cursor, AsusPTPService (touchpad).
#   Do NOT globally kill msedgewebview2 (other apps use it). Do NOT start WSL.
#   WSearch is Disabled (not Manual). SearchHost + SearchHost-owned WebView2 are quit-only;
#   DcomLaunch may COM-respawn SearchHost (do not disable DcomLaunch). Never strip CBS/WebExperience.
#
# Optional: -DisableDefenderRealtime  (opt-in only; Tamper Protection may block)
#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$DisableDefenderRealtime
)
$ErrorActionPreference = 'Continue'

function Get-RamSummary {
    $os = Get-CimInstance Win32_OperatingSystem
    $totalGB = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
    $freeGB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
    $usedGB = [math]::Round($totalGB - $freeGB, 2)
    [pscustomobject]@{ TotalGB = $totalGB; UsedGB = $usedGB; FreeGB = $freeGB }
}

function Test-NeverTouchName {
    param([string]$Name)
    if ([string]::IsNullOrWhiteSpace($Name)) { return $false }
    if ($Name -match '^(atieclxx|atiesrxx|amdfendrsr|amdfendr|RadeonSoftware|RadeonSettings)$') { return $true }
    if ($Name -match 'AMD External Events|AMD Crash Defender|amdfend') { return $true }
    if ($Name -match 'Radeon|AMD.?iGPU') { return $true }
    if ($Name -eq 'NVDisplay.Container' -or $Name -eq 'NVDisplay.ContainerLocalSystem') { return $true }
    if ($Name -match '^(chromoting|remoting_host|remoting_desktop|tailscale|tailscaled|AnyDesk)$') { return $true }
    if ($Name -match '^(Cursor|dwm|explorer|AsusPTPService)$') { return $true }
    return $false
}

function Test-ProtectedProcess {
    param([System.Diagnostics.Process]$proc)
    if (Test-NeverTouchName $proc.Name) { return $true }
    try {
        $path = $proc.Path
        if ($path -match 'job-hunter|jobhunter|NativeStart') { return $true }
        if ($path -match 'atieclxx|atiesrxx|amdfend|AMD External|Radeon|NVDisplay\.Container') { return $true }
        if ($path -match 'chromoting|remoting_host') { return $true }
    } catch {}
    return $false
}

function Test-ExtrasTarget {
    param([System.Diagnostics.Process]$proc)
    if (Test-ProtectedProcess $proc) { return $false }
    $n = $proc.Name
    $quitNames = @(
        'Taskmgr', 'SystemSettings',
        'CrossDeviceService', 'CrossDeviceResume', 'PhoneExperienceHost', 'PhoneLink', 'YourPhone',
        'Spotify', 'SpotifyWebHelper', 'SpotifyLauncher',
        'cowork-svc', 'Claude', 'claude-helper',
        'AsHotplugCtrl', 'AsMonitorControl', 'AsusAppService', 'AsusOptimization',
        'AsusOptimizationStartupTask', 'ASUSSmartDisplayControl', 'AsusSoftwareManager',
        'AsusSoftwareManagerAgent', 'AsusSwitch', 'AsusSystemAnalysis', 'AsusSystemDiagnosis',
        'GameSDK', 'DAX3API', 'SearchIndexer', 'SearchHost',
        'OfficeClickToRun', 'OfficeC2RClient', 'SDXHelper', 'nordvpn', 'NordVPN'
    )
    foreach ($q in $quitNames) {
        if ($n -eq $q) { return $true }
    }
    if ($n -eq 'crashpad_handler') {
        try { if ($proc.Path -match 'Spotify') { return $true } } catch {}
        return $false
    }
    if ($n -like 'nvcontainer*' -and $n -ne 'NVDisplay.Container') { return $true }
    if ($n -match 'NVIDIA.*(App|Overlay)' -or $n -eq 'NVIDIA Overlay') { return $true }
    if ($n -match 'Armoury|Aura|GlideX|ROGLive|Lighting' -and $n -ne 'AsusPTPService') { return $true }
    if ($n -match 'Anthropic|cowork' -and $n -notmatch 'Cursor') { return $true }
    # Search Host's WebView2 only — never a global msedgewebview2 kill.
    if ($n -eq 'msedgewebview2') {
        try {
            $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId=$($proc.Id)" -ErrorAction Stop).CommandLine
            if ($cmd -match 'webview-exe-name=SearchHost\.exe|Cortana 1\.|MicrosoftWindows\.Client\.CBS') { return $true }
        } catch {}
    }
    return $false
}

function Set-ServiceStartupSafe {
    param([string]$Name, [string]$Type)
    if (Test-NeverTouchName $Name) {
        Write-Host "BLOCKED never-touch service $Name"
        return
    }
    $startMap = @{ Disabled = 4; Manual = 3; Automatic = 2 }
    try {
        $svc = Get-Service -Name $Name -ErrorAction Stop
        if ($svc.Status -eq 'Running') {
            Stop-Service -Name $Name -Force -ErrorAction SilentlyContinue
        }
        Set-Service -Name $Name -StartupType $Type -ErrorAction Stop
        Write-Host "OK Service $Name -> $Type"
        return
    } catch {
        Write-Host "WARN Set-Service $Name`: $($_.Exception.Message)"
    }
    # Packaged services (e.g. CoworkVMService) often deny Set-Service / sc.exe; registry Start works.
    try {
        $key = "HKLM:\SYSTEM\CurrentControlSet\Services\$Name"
        if (-not (Test-Path $key)) { Write-Host "SKIP Service $Name (no registry key)"; return }
        $val = $startMap[$Type]
        if (-not $val) { throw "Unknown startup type $Type" }
        Set-ItemProperty -Path $key -Name Start -Value $val -Type DWord
        Write-Host "OK Service $Name -> $Type (registry Start=$val)"
    } catch {
        Write-Host "SKIP Service $Name`: $($_.Exception.Message)"
    }
}

$before = Get-RamSummary
Write-Host "RAM before: Used $($before.UsedGB) GB / $($before.TotalGB) GB  Free $($before.FreeGB) GB"

# --- UWP / Store startup (Settings > Apps > Startup equivalent) ---
$uwpStarts = @(
    @{ Pfn = 'MicrosoftWindows.CrossDevice_cw5n1h2txyewy'; Task = 'CrossDevice.Start' },
    @{ Pfn = 'SpotifyAB.SpotifyMusic_zpdnekdrzrea0'; Task = 'Spotify' },
    @{ Pfn = 'Claude_pzs8sxrjxfjjc'; Task = 'ClaudeStartup' }
)
$appModelBase = 'HKCU:\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData'
foreach ($u in $uwpStarts) {
    $p = Join-Path (Join-Path $appModelBase $u.Pfn) $u.Task
    try {
        if (-not (Test-Path $p)) { New-Item -Path $p -Force | Out-Null }
        # StartupTaskState: Disabled=0, DisabledByUser=1, Enabled=2
        New-ItemProperty -Path $p -Name 'State' -Value 1 -PropertyType DWord -Force | Out-Null
        New-ItemProperty -Path $p -Name 'UserEnabledStartupOnce' -Value 0 -PropertyType DWord -Force | Out-Null
        Write-Host "OK UWP startup DisabledByUser: $($u.Pfn) / $($u.Task)"
    } catch {
        Write-Host "SKIP UWP startup $($u.Task): $($_.Exception.Message)"
    }
}

$approvedPath = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'
$startupDisable = @('CrossDevice.Start', 'Spotify', 'Claude', 'ClaudeStartup', 'OneDrive', 'BraveSoftware Update', 'NordVPN', 'electron.app.Cluely')
$runKey = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run'
try {
    $run = Get-ItemProperty -Path $runKey -ErrorAction Stop
    $startupDisable += @(
        $run.PSObject.Properties.Name |
            Where-Object { $_ -like 'MicrosoftEdgeAutoLaunch_*' -or $_ -like 'MicrosoftCopilotAutoLaunch_*' -or $_ -like 'GoogleChromeAutoLaunch_*' }
    )
} catch {}
foreach ($name in ($startupDisable | Select-Object -Unique)) {
    try {
        if (-not (Test-Path $approvedPath)) { New-Item -Path $approvedPath -Force | Out-Null }
        $blob = [byte[]](3, 0, 0, 0) + [byte[]](0, 0, 0, 0, 0, 0, 0, 0)
        New-ItemProperty -Path $approvedPath -Name $name -Value $blob -PropertyType Binary -Force | Out-Null
        Write-Host "OK StartupApproved disabled: $name"
    } catch {
        Write-Host "SKIP StartupApproved $name`: $($_.Exception.Message)"
    }
}
# Remove Run values so Edge/OneDrive/Brave cannot ignore StartupApproved on next logon.
foreach ($name in @('OneDrive', 'BraveSoftware Update')) {
    try {
        if (Get-ItemProperty -Path $runKey -Name $name -ErrorAction SilentlyContinue) {
            Remove-ItemProperty -Path $runKey -Name $name -Force
            Write-Host "OK Removed HKCU Run: $name"
        }
    } catch {
        Write-Host "SKIP HKCU Run $name`: $($_.Exception.Message)"
    }
}
try {
    $run = Get-ItemProperty -Path $runKey -ErrorAction Stop
    $run.PSObject.Properties.Name | Where-Object { $_ -like 'MicrosoftEdgeAutoLaunch_*' -or $_ -like 'MicrosoftCopilotAutoLaunch_*' } | ForEach-Object {
        try {
            Remove-ItemProperty -Path $runKey -Name $_ -Force
            Write-Host "OK Removed HKCU Run: $_"
        } catch {
            Write-Host "SKIP HKCU Run $_`: $($_.Exception.Message)"
        }
    }
} catch {}

# Hide taskbar search box + Widgets if the simple per-user value exists (do not restart Explorer).
try {
    $searchKey = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Search'
    if (-not (Test-Path $searchKey)) { New-Item -Path $searchKey -Force | Out-Null }
    $cur = (Get-ItemProperty -Path $searchKey -Name SearchboxTaskbarMode -ErrorAction SilentlyContinue).SearchboxTaskbarMode
    if ($cur -ne 0) {
        New-ItemProperty -Path $searchKey -Name SearchboxTaskbarMode -Value 0 -PropertyType DWord -Force | Out-Null
        Write-Host 'OK SearchboxTaskbarMode=0 (hidden; Explorer not restarted)'
    } else {
        Write-Host 'OK SearchboxTaskbarMode already=0'
    }
    New-ItemProperty -Path $searchKey -Name BingSearchEnabled -Value 0 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $searchKey -Name CortanaConsent -Value 0 -PropertyType DWord -Force | Out-Null
    # SearchHost is COM-activated by DcomLaunch; these stop its Edge WebView2 kids without a global WebView2 kill.
    New-ItemProperty -Path $searchKey -Name IsWebView2 -Value 0 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $searchKey -Name WebControlStatus -Value 0 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $searchKey -Name WebControlSecondaryStatus -Value 0 -PropertyType DWord -Force | Out-Null
    $polUser = 'HKCU:\SOFTWARE\Policies\Microsoft\Windows\Explorer'
    if (-not (Test-Path $polUser)) { New-Item -Path $polUser -Force | Out-Null }
    New-ItemProperty -Path $polUser -Name DisableSearchBoxSuggestions -Value 1 -PropertyType DWord -Force | Out-Null
    $polSearch = 'HKCU:\SOFTWARE\Policies\Microsoft\Windows\Windows Search'
    if (-not (Test-Path $polSearch)) { New-Item -Path $polSearch -Force | Out-Null }
    New-ItemProperty -Path $polSearch -Name EnableDynamicContentInWSB -Value 0 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $polSearch -Name DisableWebSearch -Value 1 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $polSearch -Name ConnectedSearchUseWeb -Value 0 -PropertyType DWord -Force | Out-Null
    $ss = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\SearchSettings'
    if (-not (Test-Path $ss)) { New-Item -Path $ss -Force | Out-Null }
    foreach ($n in @('IsAADCloudSearchEnabled', 'IsMSACloudSearchEnabled', 'IsDeviceSearchHistoryEnabled', 'IsDynamicSearchBoxEnabled')) {
        New-ItemProperty -Path $ss -Name $n -Value 0 -PropertyType DWord -Force | Out-Null
    }
    $hklmSearch = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search'
    if (-not (Test-Path $hklmSearch)) { New-Item -Path $hklmSearch -Force | Out-Null }
    $hklmSearchVals = @{
        AllowCortana                               = 0
        AllowCortanaAboveLock                      = 0
        CortanaConsent                             = 0
        DisableWebSearch                           = 1
        ConnectedSearchUseWeb                      = 0
        ConnectedSearchUseWebOverMeteredConnections = 0
        AllowCloudSearch                           = 0
        AllowSearchToUseLocation                   = 0
        EnableDynamicContentInWSB                  = 0
        PreventRemoteQueries                       = 1
    }
    foreach ($kv in $hklmSearchVals.GetEnumerator()) {
        New-ItemProperty -Path $hklmSearch -Name $kv.Key -Value $kv.Value -PropertyType DWord -Force | Out-Null
    }
    $hklmExpl = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Explorer'
    if (-not (Test-Path $hklmExpl)) { New-Item -Path $hklmExpl -Force | Out-Null }
    New-ItemProperty -Path $hklmExpl -Name DisableSearchBoxSuggestions -Value 1 -PropertyType DWord -Force | Out-Null
    Write-Host 'OK HKCU+HKLM search web/suggestions policies (Explorer not restarted)'
} catch {
    Write-Host "SKIP search box: $($_.Exception.Message)"
}
try {
    $adv = 'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Advanced'
    if (-not (Test-Path $adv)) { New-Item -Path $adv -Force | Out-Null }
    $da = (Get-ItemProperty -Path $adv -Name TaskbarDa -ErrorAction SilentlyContinue).TaskbarDa
    if ($da -ne 0) {
        New-ItemProperty -Path $adv -Name TaskbarDa -Value 0 -PropertyType DWord -Force | Out-Null
        Write-Host 'OK TaskbarDa=0 (Widgets hidden; Explorer not restarted)'
    } else {
        Write-Host 'OK TaskbarDa already=0'
    }
} catch {
    Write-Host "SKIP Widgets TaskbarDa: $($_.Exception.Message)"
}

$officeOpen = @(Get-Process -Name WINWORD, EXCEL, OUTLOOK, POWERPNT, ONENOTE -ErrorAction SilentlyContinue).Count -gt 0
$quitLog = @()
foreach ($proc in Get-Process -ErrorAction SilentlyContinue) {
    if (-not (Test-ExtrasTarget $proc)) { continue }
    if ($proc.Name -match 'OfficeClick|OfficeC2R' -and $officeOpen) {
        $quitLog += "SKIP $($proc.Name) (Office UI open)"
        continue
    }
    try {
        Stop-Process -Id $proc.Id -ErrorAction Stop
        $mb = [math]::Round($proc.WorkingSet64 / 1MB, 1)
        $quitLog += "QUIT $($proc.Name) Id=$($proc.Id) (~${mb}MB)"
    } catch {
        $quitLog += "FAIL $($proc.Name) Id=$($proc.Id): $($_.Exception.Message)"
    }
}
if ($quitLog.Count -eq 0) { Write-Host 'No extras processes to quit.' } else { $quitLog | ForEach-Object { Write-Host $_ } }

# Services: extras only. Never AMD / chromoting / NVDisplay / AsusPTP.
$serviceTargets = @(
    @{ Name = 'CoworkVMService'; Type = 'Manual' },
    @{ Name = 'WSLService'; Type = 'Disabled' },
    @{ Name = 'GameSDK Service'; Type = 'Disabled' },
    @{ Name = 'DolbyDAXAPI'; Type = 'Disabled' },
    @{ Name = 'WSearch'; Type = 'Disabled' },
    @{ Name = 'AsusAppService'; Type = 'Disabled' },
    @{ Name = 'ASUSOptimization'; Type = 'Disabled' },
    @{ Name = 'ASUSSoftwareManager'; Type = 'Disabled' },
    @{ Name = 'ASUSSwitch'; Type = 'Disabled' },
    @{ Name = 'ASUSSystemAnalysis'; Type = 'Disabled' },
    @{ Name = 'ASUSSystemDiagnosis'; Type = 'Disabled' },
    @{ Name = 'asus'; Type = 'Disabled' },
    @{ Name = 'asusm'; Type = 'Disabled' },
    @{ Name = 'AsusROGLSLService'; Type = 'Disabled' },
    @{ Name = 'nordvpn-service'; Type = 'Disabled' },
    @{ Name = 'XblAuthManager'; Type = 'Disabled' },
    @{ Name = 'XblGameSave'; Type = 'Disabled' },
    @{ Name = 'XboxGipSvc'; Type = 'Disabled' },
    @{ Name = 'XboxNetApiSvc'; Type = 'Disabled' },
    @{ Name = 'PhoneSvc'; Type = 'Disabled' },
    @{ Name = 'FvSvc'; Type = 'Disabled' },
    @{ Name = 'edgeupdate'; Type = 'Manual' },
    @{ Name = 'MapsBroker'; Type = 'Disabled' },
    @{ Name = 'StiSvc'; Type = 'Manual' },
    @{ Name = 'SysMain'; Type = 'Manual' }
)
foreach ($s in $serviceTargets) {
    Set-ServiceStartupSafe -Name $s.Name -Type $s.Type
}

# Stop leftover runners. WSearch stays Disabled so SearchIndexer cannot respawn SearchHost kids.
foreach ($stopOnly in @('WSearch', 'WSLService')) {
    if (Test-NeverTouchName $stopOnly) { continue }
    try {
        $svc = Get-Service -Name $stopOnly -ErrorAction Stop
        if ($svc.Status -eq 'Running') {
            Stop-Service -Name $stopOnly -Force -ErrorAction Stop
            Write-Host "OK Stopped $stopOnly (start type $($svc.StartType))"
        } else {
            Write-Host "OK $stopOnly already stopped (start type $($svc.StartType))"
        }
    } catch {
        Write-Host "SKIP stop $stopOnly`: $($_.Exception.Message)"
    }
}
try {
    Disable-ScheduledTask -TaskPath '\Microsoft\Windows\Shell\' -TaskName 'IndexerAutomaticMaintenance' -ErrorAction Stop | Out-Null
    Write-Host 'OK Disabled task IndexerAutomaticMaintenance'
} catch {
    Write-Host "SKIP task IndexerAutomaticMaintenance: $($_.Exception.Message)"
}

$asusTasks = @(
    @{ Path = '\'; Name = 'ASUS Hotplug Controller' },
    @{ Path = '\'; Name = 'ASUS Monitor Control' },
    @{ Path = '\'; Name = 'ASUSSmartDisplayControl' },
    @{ Path = '\'; Name = 'ASUS Optimization 36D18D69AFC3' },
    @{ Path = '\'; Name = 'ASUS Update Checker 2.0' },
    @{ Path = '\'; Name = 'AsusSystemAnalysis_754F3273-0563-4F20-B12F-826510B07474' },
    @{ Path = '\'; Name = 'AsusSystemDiagnosis_DriverQuality' },
    @{ Path = '\ASUS\'; Name = 'AcPowerNotification' },
    @{ Path = '\ASUS\'; Name = 'ArmourySocketServer' },
    @{ Path = '\ASUS\'; Name = 'ASUSUpdateTaskMachineCore' },
    @{ Path = '\ASUS\'; Name = 'ASUSUpdateTaskMachineUA' },
    @{ Path = '\ASUS\'; Name = 'P508PowerAgent_sdk' },
    @{ Path = '\ASUS\'; Name = 'Aura Wallpaper Service' }
)
foreach ($t in $asusTasks) {
    try {
        Disable-ScheduledTask -TaskPath $t.Path -TaskName $t.Name -ErrorAction Stop | Out-Null
        Write-Host "OK Disabled task $($t.Path)$($t.Name)"
    } catch {
        Write-Host "SKIP task $($t.Path)$($t.Name): $($_.Exception.Message)"
    }
}

$nv = Get-ScheduledTask -TaskName 'NVIDIA App SelfUpdate_*' -ErrorAction SilentlyContinue
if ($nv) {
    try {
        Disable-ScheduledTask -InputObject $nv -ErrorAction Stop | Out-Null
        Write-Host 'OK Disabled NVIDIA App SelfUpdate task'
    } catch {
        Write-Host "SKIP NVIDIA SelfUpdate: $($_.Exception.Message)"
    }
}

# Extra idle updaters / OEM leftovers. Never match JobHunter* or RemotePC (Yogesh remote fallback).
Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {
    $_.State -ne 'Disabled' -and
    $_.TaskName -notlike 'JobHunter*' -and
    ($_.TaskName -like 'OneDrive Startup Task-*' -or
     $_.TaskName -like 'OneDrive Reporting Task-*' -or
     $_.TaskName -like 'BraveSoftwareUpdateTaskUser*' -or
     $_.TaskName -like 'RunPlatformExperienceHelper*' -or
     $_.TaskName -eq 'DAD.WPS.Execute.Updates' -or
     $_.TaskName -like 'SoftLanding*')
} | ForEach-Object {
    try {
        Disable-ScheduledTask -InputObject $_ -ErrorAction Stop | Out-Null
        Write-Host "OK Disabled task $($_.TaskPath)$($_.TaskName)"
    } catch {
        Write-Host "SKIP task $($_.TaskName): $($_.Exception.Message)"
    }
}

$hkAsus = 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run'
try {
    if (Get-ItemProperty -Path $hkAsus -Name 'ASUS Smart Display Control' -ErrorAction SilentlyContinue) {
        Remove-ItemProperty -Path $hkAsus -Name 'ASUS Smart Display Control' -Force
        Write-Host 'OK Removed HKLM Run: ASUS Smart Display Control'
    }
} catch {
    Write-Host "SKIP HKLM ASUS Run: $($_.Exception.Message)"
}

# Defender real-time is OPT-IN only. Default unattended run leaves it alone.
if ($DisableDefenderRealtime) {
    try {
        $st = Get-MpComputerStatus
        Write-Host "Defender before: RT=$($st.RealTimeProtectionEnabled) Tamper=$($st.IsTamperProtected)"
        Set-MpPreference -DisableRealtimeMonitoring $true -ErrorAction Stop
        Start-Sleep -Seconds 2
        $st2 = Get-MpComputerStatus
        if (-not $st2.RealTimeProtectionEnabled) {
            Write-Host 'OK Defender real-time protection is OFF'
        } else {
            Write-Host 'BLOCKED Defender RT still ON (Tamper Protection or policy). No unsafe bypass attempted.'
        }
    } catch {
        Write-Host "FAIL Defender RT: $($_.Exception.Message)"
    }
} else {
    Write-Host 'SKIP Defender (opt-in only; pass -DisableDefenderRealtime to attempt RT off)'
}

$after = Get-RamSummary
Write-Host "RAM after: Used $($after.UsedGB) GB / $($after.TotalGB) GB  Free $($after.FreeGB) GB"

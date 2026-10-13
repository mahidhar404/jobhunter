# JobHunterNightlyReboot — local times 18:00, 22:00, 02:00, 06:00.
# Refuses reboot when local time is >= 08:00 and < 18:00 (misfire guard).
# Disable: schtasks /Change /TN JobHunterNightlyReboot /DISABLE
param(
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
$Repo = 'C:\Users\yoges\job-hunter'
$TaskName = 'JobHunterNightlyReboot'
$Script = Join-Path $Repo 'scripts\windows_nightly_reboot.ps1'
$Log = Join-Path $Repo 'logs\nightly_reboot.log'

function Write-RebootLog([string]$Message) {
    $line = '{0} {1}' -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss'), $Message
    try {
        $dir = Split-Path -Parent $Log
        if (-not (Test-Path -LiteralPath $dir)) {
            New-Item -ItemType Directory -Path $dir -Force | Out-Null
        }
        Add-Content -LiteralPath $Log -Value $line -Encoding utf8
    } catch {
        Write-Host $line
    }
    Write-Host $line
}

function Test-DaytimeWindow {
    $mins = (Get-Date).Hour * 60 + (Get-Date).Minute
    return ($mins -ge (8 * 60) -and $mins -lt (18 * 60))
}

if ($Install) {
    $action = New-ScheduledTaskAction `
        -Execute 'powershell.exe' `
        -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Script`"" `
        -WorkingDirectory $Repo
    $principal = New-ScheduledTaskPrincipal `
        -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $triggers = @(
        (New-ScheduledTaskTrigger -Daily -At '18:00'),
        (New-ScheduledTaskTrigger -Daily -At '22:00'),
        (New-ScheduledTaskTrigger -Daily -At '02:00'),
        (New-ScheduledTaskTrigger -Daily -At '06:00')
    )
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -WakeToRun `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
    $settings.StartWhenAvailable = $false
    $settings.WakeToRun = $true
    Register-ScheduledTask -TaskName $TaskName `
        -Action $action `
        -Trigger $triggers `
        -Principal $principal `
        -Settings $settings `
        -Description 'Reboot at 18:00, 22:00, 02:00, and 06:00 local. Script refuses 08:00 through 18:00.' `
        -Force | Out-Null
    Write-Host "Installed $TaskName (no shutdown)."
    return
}

if (Test-DaytimeWindow) {
    Write-RebootLog 'skip: daytime window (local time >= 08:00 and < 18:00)'
    exit 0
}

Write-RebootLog 'reboot: shutdown /r /t 30 /f (outside daytime window)'
& shutdown.exe /r /t 30 /f /c 'JobHunter nightly reboot (kernel pool)'
if ($LASTEXITCODE -ne 0) {
    Write-RebootLog "error: shutdown exited $LASTEXITCODE"
    exit $LASTEXITCODE
}
exit 0

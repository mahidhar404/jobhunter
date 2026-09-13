# Deploy .wslconfig from repo to %USERPROFILE%\.wslconfig (Windows host).
# Run on spiderman after sync; then wsl --shutdown (brief downtime).
param(
    [string]$Repo = ""
)

$ErrorActionPreference = "Stop"
if (-not $Repo) {
    $Repo = Join-Path $env:USERPROFILE "job-hunter"
}
$Src = Join-Path $Repo "scripts\wslconfig.example"
$Dst = Join-Path $env:USERPROFILE ".wslconfig"

if (-not (Test-Path -LiteralPath $Src)) {
    throw "Missing $Src - sync repo first"
}

$want = Get-Content -LiteralPath $Src -Raw
$backup = $Dst + ".bak"
if (Test-Path -LiteralPath $Dst) {
    Copy-Item -LiteralPath $Dst -Destination $backup -Force
    Write-Host "[*] Backed up existing .wslconfig -> $backup"
}
Set-Content -LiteralPath $Dst -Value $want -NoNewline
Write-Host "[+] Wrote $Dst"
Write-Host "[!] Apply with: wsl --shutdown (WSL restarts on next wsl command)"

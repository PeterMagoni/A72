# ============================================================
# Sync dati dal Raspberry Pi al PC Windows per analisi
# ============================================================
# Uso da PowerShell:
#   .\deploy\sync-from-pi.ps1 [-PiHost "corna@192.168.6.100"]
# ============================================================

param(
    [string]$PiHost = "corna@192.168.6.207",
    [string]$PiDir = "/home/pi/corna_monitoring",
    [int]$Days = 7
)

$LocalDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

Write-Host "============================================================"
Write-Host "  SYNC dati da Raspberry Pi -> PC"
Write-Host "  Host: $PiHost"
Write-Host "============================================================"

# 1. Database
Write-Host ""
Write-Host "[1/2] Scaricamento database..."
scp "${PiHost}:${PiDir}/solar_monitor.db" "$LocalDir\solar_monitor.db"
Write-Host "  solar_monitor.db scaricato"

# 2. JSON recenti
Write-Host ""
Write-Host "[2/2] Scaricamento JSON recenti ($Days giorni)..."
$lettureDir = Join-Path $LocalDir "letture"
if (-not (Test-Path $lettureDir)) { New-Item -ItemType Directory -Path $lettureDir | Out-Null }

# Scarica la lista di file recenti dal Pi
$remoteFiles = ssh $PiHost "find $PiDir/letture -name '*.json' -mtime -$Days -printf '%f\n'"
$downloaded = 0
foreach ($fname in ($remoteFiles -split "`n")) {
    $fname = $fname.Trim()
    if ($fname -and -not (Test-Path (Join-Path $lettureDir $fname))) {
        scp "${PiHost}:${PiDir}/letture/$fname" "$lettureDir\$fname" 2>$null
        $downloaded++
    }
}
Write-Host "  $downloaded nuovi file JSON scaricati"

Write-Host ""
Write-Host "============================================================"
Write-Host "  Sync completato! Ora puoi lanciare:"
Write-Host "  python solar_performance.py --days $Days"
Write-Host "============================================================"

# Solarnet Monitoring - Windows Service Setup Script
# Requires NSSM (Non-Sucking Service Manager) - https://nssm.cc/

$ServiceName = "SolarnetMonitor"
$PythonExe = (Get-Command python).Source
$ScriptPath = Join-Path $PSScriptRoot "test_smartlogger.py"
$WorkDir = $PSScriptRoot

Write-Host "--- Solarnet Windows Service Setup ---" -ForegroundColor Cyan

# Check if nssm is available
if (!(Get-Command nssm -ErrorAction SilentlyContinue)) {
    Write-Host "[!] NSSM non trovato nel PATH." -ForegroundColor Yellow
    Write-Host "Scarica nssm.exe da https://nssm.cc/ e mettilo in questa cartella o nel PATH."
    exit
}

# Install Service
nssm install $ServiceName $PythonExe $ScriptPath
nssm set $ServiceName AppDirectory $WorkDir
nssm set $ServiceName Description "Solarnet Monitoring System - Huawei SmartLogger 3000A"
nssm set $ServiceName Start SERVICE_AUTO_START
nssm set $ServiceName AppStdout (Join-Path $WorkDir "logs\service_out.log")
nssm set $ServiceName AppStderr (Join-Path $WorkDir "logs\service_err.log")

Write-Host "[+] Servizio $ServiceName configurato!" -ForegroundColor Green
Write-Host "Puoi avviarlo con: Start-Service $ServiceName"
Write-Host "O controllarlo via GUI con: nssm edit $ServiceName"

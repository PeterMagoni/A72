$ErrorActionPreference = "Continue"
$pip = "C:\Users\peter.CORNASRL\Documents\pi_corna\.venv\Scripts\pip.exe"
$python = "C:\Users\peter.CORNASRL\Documents\pi_corna\.venv\Scripts\python.exe"

Write-Host "=== STEP 1: pvlib without h5py ==="
& $pip install --no-deps pvlib 2>&1
& $pip install pytz 2>&1

Write-Host ""
Write-Host "=== STEP 2: matplotlib via --pre (kiwisolver nightly) ==="
& $pip install --pre kiwisolver 2>&1
& $pip install --pre matplotlib 2>&1

Write-Host ""
Write-Host "=== RUNNING TESTS ==="
Set-Location "C:\Users\peter.CORNASRL\Documents\pi_corna"
& $python test_all_phases.py 2>&1

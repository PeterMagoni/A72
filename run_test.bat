@echo off
cd /d C:\Users\peter.CORNASRL\Documents\pi_corna
type test_all_phases.py | .venv\Scripts\python.exe
echo EXIT_CODE=%ERRORLEVEL%

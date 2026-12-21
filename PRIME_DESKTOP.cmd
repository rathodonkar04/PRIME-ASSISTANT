@echo off
setlocal
cd /d "%~dp0"
"%~dp0.venv\Scripts\python.exe" "%~dp0prime_control_panel.py"
if errorlevel 1 pause

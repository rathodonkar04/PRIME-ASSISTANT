@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-PrimeAtLogin.ps1" -StartupDelaySeconds 0
exit /b %ERRORLEVEL%

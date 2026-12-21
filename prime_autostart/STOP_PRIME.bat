@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Stop-PrimeAtLogin.ps1"
exit /b %ERRORLEVEL%

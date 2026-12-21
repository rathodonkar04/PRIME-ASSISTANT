@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Get-PrimeStatus.ps1"
set "prime_exit=%ERRORLEVEL%"
pause
exit /b %prime_exit%

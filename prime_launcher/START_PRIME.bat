@echo off
setlocal
cd /d "%~dp0.."
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-Prime.ps1"
set "prime_exit=%ERRORLEVEL%"
if not "%prime_exit%"=="0" pause
exit /b %prime_exit%

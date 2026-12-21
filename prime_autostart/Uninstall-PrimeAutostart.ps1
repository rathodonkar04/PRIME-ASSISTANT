[CmdletBinding()]
param(
    [string]$ProjectRoot = "D:\PRIME_AI",
    [string]$TaskName = "PRIME Assistant"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$AutostartRoot = Join-Path $ProjectRoot "prime_autostart"
$StopScript = Join-Path $AutostartRoot "Stop-PrimeAtLogin.ps1"

if (Test-Path -LiteralPath $StopScript -PathType Leaf) {
    & $StopScript -TaskName $TaskName
}

$task = Get-ScheduledTask `
    -TaskName $TaskName `
    -ErrorAction SilentlyContinue

if ($null -ne $task) {
    Unregister-ScheduledTask `
        -TaskName $TaskName `
        -Confirm:$false

    Write-Host "Windows-login autostart removed: $TaskName"
}
else {
    Write-Host "Windows-login autostart was already absent."
}

Write-Host "Production PRIME files were not removed or changed."
Write-Host "You can still start PRIME manually from prime_launcher."

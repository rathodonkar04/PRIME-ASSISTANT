[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$LauncherRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $LauncherRoot
$StatePath = Join-Path `
    $ProjectRoot `
    "data\prime_runtime\launcher_state.json"


function Get-Health {
    param([string]$Uri)

    try {
        return Invoke-RestMethod `
            -Uri $Uri `
            -Method Get `
            -TimeoutSec 2
    }
    catch {
        return $null
    }
}


$parakeet = Get-Health "http://127.0.0.1:8765/health"
$core = Get-Health "http://127.0.0.1:8770/health"

Write-Host "=== PRIME Service Status ==="

if ($null -eq $parakeet) {
    Write-Host "Parakeet: STOPPED OR UNAVAILABLE"
}
else {
    Write-Host "Parakeet: $($parakeet.status)"
    Write-Host "  Model: $($parakeet.model)"
    Write-Host "  Device: $($parakeet.device)"
    Write-Host "  Precision: $($parakeet.precision)"
}

if ($null -eq $core) {
    Write-Host "PRIME Core: STOPPED OR UNAVAILABLE"
}
else {
    Write-Host "PRIME Core: $($core.status)"
    if ($core.PSObject.Properties['scheduler']) { Write-Host "  Scheduler: $($core.scheduler)" }
    Write-Host "  Version: $($core.version)"
    Write-Host "  Audit chain: $($core.audit_chain)"
    Write-Host "  Capabilities: $($core.capability_count)"
}

Write-Host (
    "Launcher state: " +
    $(if (Test-Path $StatePath) { "PRESENT" } else { "NONE" })
)

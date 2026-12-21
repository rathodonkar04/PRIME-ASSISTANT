[CmdletBinding()]
param(
    [string]$ProjectRoot = "D:\PRIME_AI",
    [string]$StatePath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $ProjectRoot -PathType Container)) {
    throw "PRIME project directory was not found: $ProjectRoot"
}

$ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$RuntimeDirectory = Join-Path $ProjectRoot "data\prime_runtime"

if ([string]::IsNullOrWhiteSpace($StatePath)) {
    $StatePath = Join-Path `
        $RuntimeDirectory `
        "production_autostart_install.json"
}

if (-not (Test-Path -LiteralPath $StatePath -PathType Leaf)) {
    throw "No production-autostart installation state was found: $StatePath"
}

$state = Get-Content -LiteralPath $StatePath -Raw |
    ConvertFrom-Json

if ($state.schema_version -ne 1) {
    throw "Unsupported production-autostart installation state."
}

if (
    [System.IO.Path]::GetFullPath([string]$state.project_root) -ne
    [System.IO.Path]::GetFullPath($ProjectRoot)
) {
    throw "The rollback state belongs to a different PRIME project."
}

$AutostartRoot = Join-Path $ProjectRoot "prime_autostart"
$StopScript = Join-Path $AutostartRoot "Stop-PrimeAtLogin.ps1"
$ProductionPath = Join-Path $ProjectRoot "prime_integrated.py"
$productionBackup = [string]$state.production_backup
$autostartBackup = $null
$taskBackup = $null

# Validate every required recovery artifact before changing the active task or
# production files.
if (-not (Test-Path -LiteralPath $productionBackup -PathType Leaf)) {
    throw "Previous production entry-point backup is missing."
}

if ($state.autostart_existed -eq $true) {
    $autostartBackup = [string]$state.autostart_backup

    if (-not (Test-Path -LiteralPath $autostartBackup -PathType Container)) {
        throw "Previous autostart-directory backup is missing."
    }
}

if ($state.task_existed -eq $true) {
    $taskBackup = [string]$state.task_xml_backup

    if (-not (Test-Path -LiteralPath $taskBackup -PathType Leaf)) {
        throw "Previous scheduled-task backup is missing: $taskBackup"
    }
}

$rollbackTime = Get-Date -Format "yyyyMMdd_HHmmss"
$rollbackSnapshot = Join-Path `
    $ProjectRoot `
    "backups\prime_rollback_snapshot_$rollbackTime"

New-Item -ItemType Directory -Force $rollbackSnapshot | Out-Null

if (Test-Path -LiteralPath $StopScript -PathType Leaf) {
    try {
        & $StopScript -TaskName ([string]$state.task_name)
    }
    catch {
        Write-Warning (
            "Runtime stop reported a problem; rollback will continue: " +
            $_.Exception.Message
        )
    }
}

$currentTask = Get-ScheduledTask `
    -TaskName ([string]$state.task_name) `
    -ErrorAction SilentlyContinue

if ($null -ne $currentTask) {
    Unregister-ScheduledTask `
        -TaskName ([string]$state.task_name) `
        -Confirm:$false
}

if ($state.task_existed -eq $true) {
    $previousXml = Get-Content -LiteralPath $taskBackup -Raw
    Register-ScheduledTask `
        -TaskName ([string]$state.task_name) `
        -Xml $previousXml `
        -Force |
        Out-Null
}

if (Test-Path -LiteralPath $ProductionPath -PathType Leaf) {
    Copy-Item `
        -LiteralPath $ProductionPath `
        -Destination (Join-Path $rollbackSnapshot "promoted_prime_integrated.py")
}

Copy-Item `
    -LiteralPath $productionBackup `
    -Destination $ProductionPath `
    -Force

if (Test-Path -LiteralPath $AutostartRoot -PathType Container) {
    Move-Item `
        -LiteralPath $AutostartRoot `
        -Destination (Join-Path $rollbackSnapshot "prime_autostart")
}

if ($state.autostart_existed -eq $true) {
    Copy-Item `
        -LiteralPath $autostartBackup `
        -Destination $AutostartRoot `
        -Recurse
}

Move-Item `
    -LiteralPath $StatePath `
    -Destination (Join-Path $rollbackSnapshot "rolled_back_install_state.json")

if (
    $null -ne $state.previous_state_backup -and
    -not [string]::IsNullOrWhiteSpace(
        [string]$state.previous_state_backup
    ) -and
    (Test-Path `
        -LiteralPath ([string]$state.previous_state_backup) `
        -PathType Leaf
    )
) {
    Copy-Item `
        -LiteralPath ([string]$state.previous_state_backup) `
        -Destination $StatePath
}

Write-Host ""
Write-Host "PRIME PRODUCTION ROLLBACK PASSED"
Write-Host "Previous prime_integrated.py restored."
Write-Host "Rollback snapshot: $rollbackSnapshot"

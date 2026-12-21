[CmdletBinding()]
param(
    [string]$TaskName = "PRIME Assistant"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$AutostartRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $AutostartRoot
$StartSupervisorScript = Join-Path `
    $AutostartRoot `
    "Start-PrimeAtLogin.ps1"
$VoiceScript = Join-Path $ProjectRoot "prime_integrated.py"
$LauncherScript = Join-Path $ProjectRoot "prime_launcher\Start-Prime.ps1"
$VerifiedStopScript = Join-Path `
    $ProjectRoot `
    "prime_launcher\Stop-Prime.ps1"
$RuntimeDirectory = Join-Path $ProjectRoot "data\prime_runtime"
$StatePath = Join-Path $RuntimeDirectory "autostart_supervisor_state.json"


function Test-CommandContainsPath {
    param(
        [string]$CommandLine,
        [Parameter(Mandatory = $true)][string]$RequiredPath
    )

    if ([string]::IsNullOrWhiteSpace($CommandLine)) {
        return $false
    }

    $target = [System.IO.Path]::GetFullPath($RequiredPath)
    return $CommandLine.IndexOf(
        $target,
        [System.StringComparison]::OrdinalIgnoreCase
    ) -ge 0
}


function Stop-VerifiedProcess {
    param(
        [Parameter(Mandatory = $true)][int]$ProcessId,
        [Parameter(Mandatory = $true)][string]$RequiredPath,
        [Parameter(Mandatory = $true)][string]$Label
    )

    if ($ProcessId -le 0) {
        return
    }

    $processInfo = Get-CimInstance `
        -ClassName Win32_Process `
        -Filter "ProcessId = $ProcessId" `
        -ErrorAction SilentlyContinue

    if ($null -eq $processInfo) {
        return
    }

    if (-not (Test-CommandContainsPath `
        -CommandLine $processInfo.CommandLine `
        -RequiredPath $RequiredPath
    )) {
        Write-Warning (
            "Refusing to stop PID $ProcessId because it is not $Label."
        )
        return
    }

    Stop-Process -Id $ProcessId -ErrorAction Stop
    Write-Host "$Label stopped (PID $ProcessId)."
}


if (Test-Path -LiteralPath $VoiceScript -PathType Leaf) {
    $voiceTarget = [System.IO.Path]::GetFullPath($VoiceScript)
    $voiceProcesses = @(
        Get-CimInstance -ClassName Win32_Process |
            Where-Object {
                $_.Name -match '^pythonw?\.exe$' -and
                -not [string]::IsNullOrWhiteSpace($_.CommandLine) -and
                $_.CommandLine.IndexOf(
                    $voiceTarget,
                    [System.StringComparison]::OrdinalIgnoreCase
                ) -ge 0
            }
    )

    foreach ($voiceProcess in $voiceProcesses) {
        Stop-Process -Id $voiceProcess.ProcessId -ErrorAction Stop
        Write-Host (
            "PRIME voice stopped (PID $($voiceProcess.ProcessId))."
        )
    }
}

$state = $null

if (Test-Path -LiteralPath $StatePath -PathType Leaf) {
    $state = Get-Content -LiteralPath $StatePath -Raw |
        ConvertFrom-Json

    if ($state.schema_version -ne 1) {
        throw "Unsupported PRIME autostart state format."
    }

    Start-Sleep -Seconds 2

    Stop-VerifiedProcess `
        -ProcessId ([int]$state.launcher_process_id) `
        -RequiredPath $LauncherScript `
        -Label "PRIME launcher"

    Stop-VerifiedProcess `
        -ProcessId ([int]$state.supervisor_process_id) `
        -RequiredPath $StartSupervisorScript `
        -Label "PRIME autostart supervisor"
}

$task = Get-ScheduledTask `
    -TaskName $TaskName `
    -ErrorAction SilentlyContinue

if ($null -ne $task -and $task.State -eq "Running") {
    Stop-ScheduledTask -TaskName $TaskName
    Write-Host "Scheduled PRIME instance stopped."
}

if (Test-Path -LiteralPath $VerifiedStopScript -PathType Leaf) {
    & $VerifiedStopScript -Quiet
}

Write-Host "PRIME background runtime is stopped."

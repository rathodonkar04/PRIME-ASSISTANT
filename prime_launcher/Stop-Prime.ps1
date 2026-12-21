[CmdletBinding()]
param(
    [string]$StatePath,
    [switch]$Quiet
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$LauncherRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $LauncherRoot
$WslExecutable = Join-Path $env:SystemRoot "System32\wsl.exe"
$ParakeetStopScript = Join-Path $LauncherRoot "stop_parakeet_service.sh"

if (-not $StatePath) {
    $StatePath = Join-Path `
        $ProjectRoot `
        "data\prime_runtime\launcher_state.json"
}


function ConvertTo-PrimeWslPath {
    param(
        [Parameter(Mandatory = $true)]
        [string]$WindowsPath
    )

    $resolved = (Resolve-Path -LiteralPath $WindowsPath).Path

    if ($resolved -notmatch '^([A-Za-z]):\\(.*)$') {
        throw "Cannot convert path to WSL format: $resolved"
    }

    $drive = $Matches[1].ToLowerInvariant()
    $remainder = $Matches[2].Replace('\', '/')
    return "/mnt/$drive/$remainder"
}


function Stop-VerifiedWindowsProcess {
    param(
        [Parameter(Mandatory = $true)]
        [int]$ProcessId,

        [Parameter(Mandatory = $true)]
        [string]$RequiredCommandText,

        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    if ($ProcessId -le 0) {
        return
    }

    $processInfo = Get-CimInstance `
        -ClassName Win32_Process `
        -Filter "ProcessId = $ProcessId" `
        -ErrorAction SilentlyContinue

    if ($null -eq $processInfo) {
        if (-not $Quiet) {
            Write-Host "$Label is already stopped."
        }

        return
    }

    if (
        [string]::IsNullOrWhiteSpace($processInfo.CommandLine) -or
        $processInfo.CommandLine -notlike "*$RequiredCommandText*"
    ) {
        Write-Warning (
            "Refusing to stop PID $ProcessId because its command " +
            "line does not match $Label."
        )
        return
    }

    Stop-Process -Id $ProcessId -ErrorAction Stop

    if (-not $Quiet) {
        Write-Host "$Label stopped."
    }
}


if (-not (Test-Path -LiteralPath $StatePath)) {
    if (-not $Quiet) {
        Write-Host "No launcher-owned PRIME services were recorded."
    }

    exit 0
}

$state = Get-Content -LiteralPath $StatePath -Raw |
    ConvertFrom-Json

if ($state.schema_version -ne 1) {
    throw "Unsupported PRIME launcher state format."
}

if ($state.core.started_by_launcher -eq $true) {
    Stop-VerifiedWindowsProcess `
        -ProcessId ([int]$state.core.windows_process_id) `
        -RequiredCommandText "prime_core_server.py" `
        -Label "PRIME Core"
}

if ($state.parakeet.started_by_launcher -eq $true) {
    if (-not (Test-Path -LiteralPath $ParakeetStopScript)) {
        throw "Parakeet stop script is missing."
    }

    $wslStopPath = ConvertTo-PrimeWslPath `
        -WindowsPath $ParakeetStopScript

    & $WslExecutable --exec bash $wslStopPath

    if ($LASTEXITCODE -ne 0) {
        throw "Parakeet did not stop cleanly."
    }

    $wrapperPid = [int]$state.parakeet.windows_process_id

    Stop-VerifiedWindowsProcess `
        -ProcessId $wrapperPid `
        -RequiredCommandText "start_parakeet_service.sh" `
        -Label "Parakeet WSL wrapper"
}

Remove-Item -LiteralPath $StatePath -Force

if (-not $Quiet) {
    Write-Host "PRIME launcher services stopped safely."
}

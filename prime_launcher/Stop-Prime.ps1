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
        -ErrorAction Stop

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
        throw "Process identity mismatch. Launcher state preserved."
    }

    if ($Label -eq "PRIME Core") {
        $signal = Join-Path $ProjectRoot "data\prime_runtime\stop-core-$ProcessId"
        New-Item -Path $signal -ItemType File -Force | Out-Null
        $running = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
        if ($running -and -not $running.WaitForExit(30000)) {
            throw "Core is still draining work. Retry stop after active jobs finish."
        }
    } elseif ($Label -eq "PRIME voice") {
        # A Windows venv may create a second Python process under the wrapper.
        $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $ProcessId" -ErrorAction Stop
        foreach ($child in $children) {
            if ($child.Name -match '^pythonw?\.exe$' -and $child.CommandLine -like "*$RequiredCommandText*") {
                Stop-Process -Id $child.ProcessId -ErrorAction Stop
            }
        }
        $parent = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
        if ($parent -and -not $parent.WaitForExit(1000)) { $parent.Kill() }
    } else {
        Stop-Process -Id $ProcessId -ErrorAction Stop
    }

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

if ($state.schema_version -ne 1 -or $state.project_root -ne $ProjectRoot) {
    throw "Unsupported PRIME launcher state format."
}

if ($state.PSObject.Properties['voice_pid'] -and $state.voice_pid -gt 0) {
    Stop-VerifiedWindowsProcess -ProcessId $state.voice_pid -RequiredCommandText (Join-Path $ProjectRoot "prime_integrated.py") -Label "PRIME voice"
}
if ($state.core.started_by_launcher -eq $true) {
    Stop-VerifiedWindowsProcess `
        -ProcessId ([int]$state.core.windows_process_id) `
        -RequiredCommandText (Join-Path $ProjectRoot "prime_core_server.py") `
        -Label "PRIME Core"
}

if ($state.parakeet.started_by_launcher -eq $true -and
    (Get-Process -Id $state.parakeet.windows_process_id -ErrorAction SilentlyContinue)) {
    $wrapper = Get-CimInstance Win32_Process -Filter "ProcessId = $($state.parakeet.windows_process_id)" -ErrorAction Stop
    if ($wrapper.CommandLine -notlike "*start_parakeet_service.sh*") {
        throw "WSL wrapper mismatch. Refusing to stop Parakeet."
    }
    if (-not (Test-Path -LiteralPath $ParakeetStopScript)) {
        throw "Parakeet stop script is missing."
    }

    $wslStopPath = ConvertTo-PrimeWslPath `
        -WindowsPath $ParakeetStopScript

    & $WslExecutable --distribution PRIME-STT --user prime --exec bash $wslStopPath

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

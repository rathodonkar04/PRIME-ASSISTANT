[CmdletBinding()]
param(
    [ValidateRange(30, 600)]
    [int]$ParakeetTimeoutSeconds = 240,

    [ValidateRange(5, 120)]
    [int]$CoreTimeoutSeconds = 30,

    [switch]$KeepServices
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$LauncherRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $LauncherRoot
$PythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$CoreScript = Join-Path $ProjectRoot "prime_core_server.py"
$VoiceScript = Join-Path $ProjectRoot "prime_integrated.py"
$SileroRecorder = Join-Path $ProjectRoot "prime_command_recorder_silero.py"
$CoreConfig = Join-Path $ProjectRoot "data\prime_core\config.json"
$RuntimeDirectory = Join-Path $ProjectRoot "data\prime_runtime"
$LogDirectory = Join-Path $ProjectRoot "logs"
$StatePath = Join-Path $RuntimeDirectory "launcher_state.json"
$ParakeetStartScript = Join-Path $LauncherRoot "start_parakeet_service.sh"
$ParakeetStopScript = Join-Path $LauncherRoot "stop_parakeet_service.sh"
$ParakeetHealthUrl = "http://127.0.0.1:8765/health"
$CoreHealthUrl = "http://127.0.0.1:8770/health"
$WslExecutable = Join-Path $env:SystemRoot "System32\wsl.exe"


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


function Get-PrimeHealth {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Uri
    )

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


function Wait-PrimeHealth {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name,

        [Parameter(Mandatory = $true)]
        [string]$Uri,

        [Parameter(Mandatory = $true)]
        [int]$TimeoutSeconds,

        [System.Diagnostics.Process]$Process
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)

    while ((Get-Date) -lt $deadline) {
        $health = Get-PrimeHealth -Uri $Uri

        if (
            $null -ne $health -and
            $health.status -eq "ready"
        ) {
            return $health
        }

        if ($null -ne $Process) {
            $Process.Refresh()

            if ($Process.HasExited) {
                throw (
                    "$Name exited before becoming ready " +
                    "with code $($Process.ExitCode)."
                )
            }
        }

        Start-Sleep -Milliseconds 750
    }

    throw "$Name did not become ready within $TimeoutSeconds seconds."
}


function Save-PrimeLauncherState {
    $state = [ordered]@{
        schema_version = 1
        created_at = (Get-Date).ToString("o")
        project_root = $ProjectRoot
        parakeet = [ordered]@{
            started_by_launcher = $script:StartedParakeet
            windows_process_id = if (
                $null -ne $script:ParakeetProcess
            ) {
                $script:ParakeetProcess.Id
            }
            else {
                0
            }
            health_url = $ParakeetHealthUrl
        }
        core = [ordered]@{
            started_by_launcher = $script:StartedCore
            windows_process_id = if (
                $null -ne $script:CoreProcess
            ) {
                $script:CoreProcess.Id
            }
            else {
                0
            }
            health_url = $CoreHealthUrl
        }
    }

    $state |
        ConvertTo-Json -Depth 5 |
        Set-Content -LiteralPath $StatePath -Encoding UTF8
}


$requiredFiles = @(
    $PythonPath,
    $CoreScript,
    $VoiceScript,
    $SileroRecorder,
    $CoreConfig,
    $WslExecutable,
    $ParakeetStartScript,
    $ParakeetStopScript
)

foreach ($requiredFile in $requiredFiles) {
    if (-not (Test-Path -LiteralPath $requiredFile)) {
        throw "Required PRIME file is missing: $requiredFile"
    }
}

New-Item -ItemType Directory -Force $RuntimeDirectory |
    Out-Null

New-Item -ItemType Directory -Force $LogDirectory |
    Out-Null

$script:ParakeetProcess = $null
$script:CoreProcess = $null
$script:StartedParakeet = $false
$script:StartedCore = $false
$launcherOwnsServices = $false
$exitCode = 0

Write-Host ("=" * 56)
Write-Host "PRIME Unified Launcher"
Write-Host ("=" * 56)
Write-Host "Project: $ProjectRoot"
Write-Host ""

try {
    $parakeetHealth = Get-PrimeHealth -Uri $ParakeetHealthUrl

    if (
        $null -ne $parakeetHealth -and
        $parakeetHealth.status -eq "ready"
    ) {
        Write-Host "[1/3] Parakeet is already ready."
    }
    else {
        Write-Host "[1/3] Starting Parakeet in WSL..."
        Write-Host "      Initial model loading can take about one minute."

        $wslStartPath = ConvertTo-PrimeWslPath `
            -WindowsPath $ParakeetStartScript

        $script:ParakeetProcess = Start-Process `
            -FilePath $WslExecutable `
            -ArgumentList @(
                "--exec",
                "bash",
                $wslStartPath
            ) `
            -WindowStyle Hidden `
            -PassThru

        $script:StartedParakeet = $true
        $launcherOwnsServices = $true
        Save-PrimeLauncherState

        $parakeetHealth = Wait-PrimeHealth `
            -Name "Parakeet" `
            -Uri $ParakeetHealthUrl `
            -TimeoutSeconds $ParakeetTimeoutSeconds `
            -Process $script:ParakeetProcess

        Write-Host (
            "      Ready: " +
            $parakeetHealth.model
        )
    }

    $coreHealth = Get-PrimeHealth -Uri $CoreHealthUrl

    if (
        $null -ne $coreHealth -and
        $coreHealth.status -eq "ready" -and
        $coreHealth.audit_chain -eq "verified"
    ) {
        Write-Host "[2/3] PRIME Core is already ready."
    }
    else {
        Write-Host "[2/3] Starting PRIME Core..."

        $coreOutputLog = Join-Path `
            $LogDirectory `
            "prime_core_runtime.out.log"

        $coreErrorLog = Join-Path `
            $LogDirectory `
            "prime_core_runtime.err.log"

        $script:CoreProcess = Start-Process `
            -FilePath $PythonPath `
            -ArgumentList @(
                "-u",
                $CoreScript
            ) `
            -WorkingDirectory $ProjectRoot `
            -RedirectStandardOutput $coreOutputLog `
            -RedirectStandardError $coreErrorLog `
            -WindowStyle Hidden `
            -PassThru

        $script:StartedCore = $true
        $launcherOwnsServices = $true
        Save-PrimeLauncherState

        $coreHealth = Wait-PrimeHealth `
            -Name "PRIME Core" `
            -Uri $CoreHealthUrl `
            -TimeoutSeconds $CoreTimeoutSeconds `
            -Process $script:CoreProcess
    }

    if ($coreHealth.audit_chain -ne "verified") {
        throw "PRIME Core audit-chain verification failed."
    }

    Write-Host (
        "      Core ready: version " +
        $coreHealth.version +
        ", capabilities " +
        $coreHealth.capability_count
    )

    Write-Host "[3/3] Starting PRIME voice..."
    Write-Host ""

    & $PythonPath $VoiceScript

    if ($LASTEXITCODE -ne 0) {
        throw "PRIME voice exited with code $LASTEXITCODE."
    }
}
catch {
    $exitCode = 1
    Write-Host ""
    Write-Host "PRIME LAUNCH FAILED" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    Write-Host "Windows logs: $LogDirectory"
    Write-Host "Parakeet log inside WSL:"
    Write-Host "  ~/prime_stt_lab/logs/prime_parakeet_runtime.log"
}
finally {
    if ($launcherOwnsServices -and -not $KeepServices) {
        Write-Host ""
        Write-Host "Stopping services started by this launcher..."

        & (Join-Path $LauncherRoot "Stop-Prime.ps1") `
            -StatePath $StatePath `
            -Quiet
    }
    elseif ($launcherOwnsServices -and $KeepServices) {
        Write-Host ""
        Write-Host "Services remain running because -KeepServices was used."
        Write-Host "Stop them with prime_launcher\STOP_PRIME.bat."
    }
}

exit $exitCode

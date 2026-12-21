[CmdletBinding()]
param(
    [ValidateRange(30, 600)]
    [int]$ParakeetTimeoutSeconds = 240,

    [ValidateRange(5, 120)]
    [int]$CoreTimeoutSeconds = 30,

    [switch]$KeepServices,
    [switch]$TextOnly,
    [switch]$SpeechCheck,
    [switch]$SkipParakeet
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$LauncherRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $LauncherRoot
$PythonPath = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$CoreScript = Join-Path $ProjectRoot "prime_core_server.py"
$VoiceScript = Join-Path $ProjectRoot "prime_integrated.py"
$CoreConfig = Join-Path $ProjectRoot "data\prime_core\config.json"
$RuntimeDirectory = Join-Path $ProjectRoot "data\prime_runtime"
$LogDirectory = Join-Path $ProjectRoot "logs"
$StatePath = Join-Path $RuntimeDirectory "launcher_state.json"
$ParakeetStartScript = Join-Path $LauncherRoot "start_parakeet_service.sh"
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
        voice_pid = $script:VoicePid
        voice_status = $script:VoiceStatus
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

    $temporary = "$StatePath.$PID.tmp"
    $state | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $temporary -Encoding UTF8
    if (Test-Path -LiteralPath $StatePath) {
        [System.IO.File]::Replace($temporary, $StatePath, [System.Management.Automation.Language.NullString]::Value)
    } else {
        [System.IO.File]::Move($temporary, $StatePath)
    }
}


$script:VoicePid = 0
$script:VoiceStatus = "offline"
$requiredFiles = @($PythonPath, $CoreScript, $CoreConfig)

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


$mutex = New-Object System.Threading.Mutex($false, "Local\PRIME_AI_Launcher")
try { $owned = $mutex.WaitOne(0) }
catch [System.Threading.AbandonedMutexException] { $owned = $true }
if (-not $owned) { Write-Host "PRIME launcher already active."; exit 0 }
$coreReady = $false
try {
    # Preserve ownership when reattaching after a text-only start.
    if (Test-Path $StatePath) {
        $previous = Get-Content -Raw -LiteralPath $StatePath | ConvertFrom-Json
        if ($previous.project_root -ne $ProjectRoot) { throw "Launcher state belongs to another project." }
        if ($previous.PSObject.Properties['voice_pid'] -and $previous.voice_pid -gt 0) {
            $speaker = Get-CimInstance Win32_Process -Filter "ProcessId = $($previous.voice_pid)"
            if ($speaker -and $speaker.CommandLine -like "*$VoiceScript*") {
                Write-Host "Voice already running."
                exit 0
            }
        }
        foreach ($key in 'core','parakeet') {
            $entry = $previous.$key
            if ($entry.started_by_launcher) {
                $old = Get-Process -Id $entry.windows_process_id -ErrorAction SilentlyContinue
                if ($old -and $old.StartTime -le [datetime]$previous.created_at) {
                    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $($old.Id)"
                    $expected = if ($key -eq 'core') { $CoreScript } else { 'start_parakeet_service.sh' }
                    if (-not $processInfo -or $processInfo.CommandLine -notlike "*$expected*") { continue }
                    if ($key -eq 'core') { $script:CoreProcess=$old; $script:StartedCore=$true }
                    else { $script:ParakeetProcess=$old; $script:StartedParakeet=$true }
                }
            }
        }
    }
    $coreHealth = Get-PrimeHealth -Uri $CoreHealthUrl

    if (
        $null -ne $coreHealth -and
        $coreHealth.status -eq "ready" -and
        $coreHealth.audit_chain -eq "verified"
    ) {
        Write-Host "[1/3] PRIME Core is already ready."
    }
    elseif ($null -ne $coreHealth -or $script:StartedCore) {
        throw "Existing Core is not ready or its audit chain is unverified. Check status before restarting."
    }
    else {
        Write-Host "[1/3] Starting PRIME Core..."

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
                ('"{0}"' -f $CoreScript)
            ) `
            -WorkingDirectory $ProjectRoot `
            -RedirectStandardOutput $coreOutputLog `
            -RedirectStandardError $coreErrorLog `
            -WindowStyle Hidden `
            -PassThru

        $null = $script:CoreProcess.Handle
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


    $coreReady = $true
    Save-PrimeLauncherState
    if ($TextOnly) { Write-Host "Text-only mode."; exit 0 }
    if (-not $SkipParakeet) {
        try {
            $parakeetHealth = Get-PrimeHealth -Uri $ParakeetHealthUrl

            if (
                $null -ne $parakeetHealth -and
                $parakeetHealth.status -eq "ready"
            ) {
                Write-Host "[2/3] Parakeet is already ready."
            }
            elseif ($script:StartedParakeet) {
                Write-Warning "Parakeet is still loading. Using fallback until ready."
            }
            else {
                Write-Host "[2/3] Starting Parakeet in WSL..."
                Write-Host "      Initial model loading can take about one minute."

                $wslStartPath = ConvertTo-PrimeWslPath `
                    -WindowsPath $ParakeetStartScript

                $script:ParakeetProcess = Start-Process `
                    -FilePath $WslExecutable `
                    -ArgumentList @(
                        "--distribution", "PRIME-STT", "--user", "prime",
                        "--exec",
                        "bash",
                        ('"{0}"' -f $wslStartPath)
                    ) `
                    -WindowStyle Hidden `
                    -PassThru

                $null = $script:ParakeetProcess.Handle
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


        } catch {
            Write-Warning ("Primary speech unavailable: " + $_.Exception.Message)
            if ($script:ParakeetProcess -and $script:ParakeetProcess.HasExited) {
                $script:StartedParakeet = $false
                $script:ParakeetProcess = $null
            }
        }
    }
    Write-Host "[3/3] Starting PRIME voice with offline fallback..."
    $voiceArgs = @('-u', ('"{0}"' -f $VoiceScript))
    if ($SpeechCheck) { $voiceArgs += '--check-speech' }
    $voice = Start-Process -FilePath $PythonPath -ArgumentList $voiceArgs -WorkingDirectory $ProjectRoot -NoNewWindow -PassThru
    $null = $voice.Handle
    $script:VoicePid = $voice.Id
    $script:VoiceStatus = "starting"
    Save-PrimeLauncherState
    $voice.WaitForExit()
    $exitCode = $voice.ExitCode
    $script:VoicePid = 0
    $script:VoiceStatus = "offline"
    if (Test-Path $StatePath) {
        if ($exitCode -ne 0) {
            Write-Warning "Voice exited with code $exitCode. Core remains available in text mode."
            $script:VoiceStatus = "failed"
        } elseif ($SpeechCheck) {
            $script:VoiceStatus = "checked"
        }
        Save-PrimeLauncherState
    }
}
catch {
    $exitCode = 1
    Write-Warning $_.Exception.Message
    if ($coreReady) { Write-Host "Core remains available for typed commands." }
}
finally {
    if ($launcherOwnsServices -and -not $KeepServices -and -not $coreReady) {
        & (Join-Path $LauncherRoot "Stop-Prime.ps1") -StatePath $StatePath -Quiet
    }
    $mutex.ReleaseMutex()
    $mutex.Dispose()
}
exit $exitCode

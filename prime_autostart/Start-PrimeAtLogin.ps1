[CmdletBinding()]
param(
    [ValidateRange(0, 300)]
    [int]$StartupDelaySeconds = 20
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$AutostartRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $AutostartRoot
$LauncherPath = Join-Path $ProjectRoot "prime_launcher\Start-Prime.ps1"
$VoiceScript = Join-Path $ProjectRoot "prime_integrated.py"
$RuntimeDirectory = Join-Path $ProjectRoot "data\prime_runtime"
$LogDirectory = Join-Path $ProjectRoot "logs"
$StatePath = Join-Path $RuntimeDirectory "autostart_supervisor_state.json"
$ConfigPath = Join-Path $AutostartRoot "autostart_config.json"
$PowerShellPath = Join-Path `
    $env:SystemRoot `
    "System32\WindowsPowerShell\v1.0\powershell.exe"
$LauncherOutputLog = Join-Path `
    $LogDirectory `
    "prime_autostart_runtime.out.log"
$LauncherErrorLog = Join-Path `
    $LogDirectory `
    "prime_autostart_runtime.err.log"
$SupervisorLog = Join-Path `
    $LogDirectory `
    "prime_autostart_supervisor.log"
$MutexName = "Local\PRIME_AI_Autostart_Supervisor"


function Write-PrimeSupervisorLog {
    param([Parameter(Mandatory = $true)][string]$Message)

    $line = "{0} {1}" -f (Get-Date).ToString("o"), $Message
    Add-Content -LiteralPath $SupervisorLog -Value $line -Encoding UTF8
}


function Get-PrimeVoiceProcesses {
    $target = [System.IO.Path]::GetFullPath($VoiceScript)

    return @(
        Get-CimInstance -ClassName Win32_Process |
            Where-Object {
                $_.Name -match '^pythonw?\.exe$' -and
                -not [string]::IsNullOrWhiteSpace($_.CommandLine) -and
                $_.CommandLine.IndexOf(
                    $target,
                    [System.StringComparison]::OrdinalIgnoreCase
                ) -ge 0
            }
    )
}


$requiredFiles = @(
    $LauncherPath,
    $PowerShellPath,
    $ConfigPath
)

foreach ($requiredFile in $requiredFiles) {
    if (-not (Test-Path -LiteralPath $requiredFile -PathType Leaf)) {
        throw "Required PRIME file is missing: $requiredFile"
    }
}

New-Item -ItemType Directory -Force $RuntimeDirectory | Out-Null
New-Item -ItemType Directory -Force $LogDirectory | Out-Null

$mutex = New-Object System.Threading.Mutex($false, $MutexName)
$mutexAcquired = $false
$launcherProcess = $null

try {
    try {
        $mutexAcquired = $mutex.WaitOne(0, $false)
    }
    catch [System.Threading.AbandonedMutexException] {
        $mutexAcquired = $true
    }

    if (-not $mutexAcquired) {
        Write-PrimeSupervisorLog "A PRIME autostart supervisor is already running."
        exit 0
    }

    $existingVoice = @(Get-PrimeVoiceProcesses)

    if ($existingVoice.Count -gt 0) {
        Write-PrimeSupervisorLog (
            "PRIME voice is already running; no duplicate was started."
        )
        exit 0
    }

    $configuration = Get-Content -LiteralPath $ConfigPath -Raw |
        ConvertFrom-Json

    if (-not [string]::IsNullOrWhiteSpace($configuration.display_name)) {
        $env:PRIME_DISPLAY_NAME = [string]$configuration.display_name
    }

    if ($StartupDelaySeconds -gt 0) {
        Write-PrimeSupervisorLog (
            "Waiting $StartupDelaySeconds seconds for Windows audio and WSL."
        )
        Start-Sleep -Seconds $StartupDelaySeconds
    }

    $existingVoice = @(Get-PrimeVoiceProcesses)

    if ($existingVoice.Count -gt 0) {
        Write-PrimeSupervisorLog (
            "PRIME voice started during the delay; no duplicate was started."
        )
        exit 0
    }

    $launcherArguments = @(
        "-NoLogo",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        ('"{0}"' -f $LauncherPath)
    )

    $launcherProcess = Start-Process `
        -FilePath $PowerShellPath `
        -ArgumentList $launcherArguments `
        -WorkingDirectory $ProjectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $LauncherOutputLog `
        -RedirectStandardError $LauncherErrorLog `
        -PassThru

    $null = $launcherProcess.Handle
    $state = [ordered]@{
        schema_version = 1
        started_at = (Get-Date).ToString("o")
        project_root = $ProjectRoot
        supervisor_process_id = $PID
        launcher_process_id = $launcherProcess.Id
        voice_script = $VoiceScript
        launcher_script = $LauncherPath
    }

    $state |
        ConvertTo-Json -Depth 4 |
        Set-Content -LiteralPath $StatePath -Encoding UTF8

    Write-PrimeSupervisorLog (
        "Started PRIME launcher as PID $($launcherProcess.Id)."
    )

    $launcherProcess.WaitForExit()
    $launcherExitCode = $launcherProcess.ExitCode

    Write-PrimeSupervisorLog (
        "PRIME launcher exited with code $launcherExitCode."
    )

    exit $launcherExitCode
}
catch {
    Write-PrimeSupervisorLog ("Autostart failure: " + $_.Exception.Message)
    throw
}
finally {
    if ($mutexAcquired) {
        try {
            $mutex.ReleaseMutex()
        }
        catch {
            # The process is already ending; never hide the original result.
        }
    }

    $mutex.Dispose()
}

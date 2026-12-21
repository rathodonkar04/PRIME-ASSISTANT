[CmdletBinding()]
param([string]$ProjectRoot = "D:\PRIME_AI", [string]$Backup)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
if (-not $Backup) {
    $Backup = [IO.File]::ReadAllText((Join-Path $ProjectRoot "prime_desktop_tools\latest_backup.txt")).Trim()
}
$Root = (Resolve-Path -LiteralPath $ProjectRoot).Path.TrimEnd('\')
$Backup = (Resolve-Path -LiteralPath $Backup).Path
if (-not $Backup.StartsWith(($Root+'\backups\'),[StringComparison]::OrdinalIgnoreCase)) {
    throw "The backup must be inside this PRIME project's backups folder."
}
$Manifest = Get-Content -LiteralPath (Join-Path $Backup "restore.json") -Raw | ConvertFrom-Json
if ($Manifest.project -ne $Root) { throw "Backup belongs to a different project." }
foreach ($Item in $Manifest.files) {
    $Target = [IO.Path]::GetFullPath((Join-Path $Root $Item.path))
    if (-not $Target.StartsWith(($Root+'\'),[StringComparison]::OrdinalIgnoreCase)) { throw "Invalid restore path." }
    if ($Item.existed -and -not (Test-Path -LiteralPath (Join-Path $Backup $Item.path) -PathType Leaf)) { throw "Incomplete backup." }
}
$Task = Get-ScheduledTask -TaskName "PRIME Assistant"
$WasEnabled = [bool]$Task.Settings.Enabled
try {
    Disable-ScheduledTask -TaskName "PRIME Assistant" | Out-Null
    & (Join-Path $Root "prime_autostart\STOP_PRIME.bat")
    if ($LASTEXITCODE -ne 0) { throw "Could not stop PRIME." }
    foreach ($Item in $Manifest.files) {
        $Destination = Join-Path $Root $Item.path
        if ($Item.existed) { Copy-Item -LiteralPath (Join-Path $Backup $Item.path) -Destination $Destination -Force }
        elseif (Test-Path -LiteralPath $Destination -PathType Leaf) { Remove-Item -LiteralPath $Destination -Force }
    }
}
finally { if ($WasEnabled) { Enable-ScheduledTask -TaskName "PRIME Assistant" | Out-Null } }
Write-Host "Previous code restored. Notes, task history, settings and workspace files were kept."
Write-Host "Start PRIME with prime_autostart\RUN_PRIME_NOW.bat."

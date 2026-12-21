param(
    [string]$ProjectRoot = "D:\PRIME_AI",

    [ValidatePattern("^[a-z0-9][a-z0-9._-]{1,79}$")]
    [string]$Model = "gpt-5.6-terra",

    [ValidateSet("none", "low", "medium", "high", "xhigh", "max")]
    [string]$ReasoningEffort = "medium",

    [ValidateRange(800, 12000)]
    [int]$MaxOutputTokens = 5000
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$ResearchModule = Join-Path $ProjectRoot "prime_research.py"
$DataDirectory = Join-Path $ProjectRoot "data\prime_research"
$SettingsPath = Join-Path $DataDirectory "settings.json"
$KeyPath = Join-Path $DataDirectory "openai_key.dpapi"

foreach ($RequiredPath in @($Python, $ResearchModule)) {
    if (-not (Test-Path -LiteralPath $RequiredPath)) {
        throw "Required PRIME file is missing: $RequiredPath"
    }
}

New-Item -ItemType Directory -Force $DataDirectory | Out-Null

Write-Host "=== PRIME Research Configuration ==="
Write-Host ""
Write-Host "This sends only an explicit research topic to the OpenAI Responses API."
Write-Host "Use an API project you are authorized to use."
Write-Host "The key is encrypted for this Windows account with DPAPI."
Write-Host "It will not be printed or written as plaintext."
Write-Host ""

$SecureKey = Read-Host "Paste the authorized OpenAI API key" -AsSecureString

if ($SecureKey.Length -lt 20) {
    $SecureKey.Dispose()
    throw "The supplied API key is too short. Nothing was changed."
}

$EncryptedKey = ConvertFrom-SecureString -SecureString $SecureKey
$SecureKey.Dispose()

if ([string]::IsNullOrWhiteSpace($EncryptedKey)) {
    throw "Windows could not encrypt the API key. Nothing was changed."
}

$Utf8 = New-Object System.Text.UTF8Encoding($false)
$KeyTemporary = "$KeyPath.$([guid]::NewGuid().ToString('N')).tmp"
$SettingsTemporary = "$SettingsPath.$([guid]::NewGuid().ToString('N')).tmp"

try {
    [System.IO.File]::WriteAllText(
        $KeyTemporary,
        $EncryptedKey,
        $Utf8
    )

    $Settings = [ordered]@{
        schema_version = 1
        model = $Model
        reasoning_effort = $ReasoningEffort
        max_output_tokens = $MaxOutputTokens
    }

    $SettingsJson = $Settings | ConvertTo-Json -Depth 4

    [System.IO.File]::WriteAllText(
        $SettingsTemporary,
        "$SettingsJson`n",
        $Utf8
    )

    if (Test-Path -LiteralPath $KeyPath) {
        $Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
        Copy-Item `
            -LiteralPath $KeyPath `
            -Destination (Join-Path $DataDirectory "openai_key_backup_$Timestamp.dpapi")
    }

    Move-Item -LiteralPath $KeyTemporary -Destination $KeyPath -Force
    Move-Item -LiteralPath $SettingsTemporary -Destination $SettingsPath -Force
}
finally {
    $EncryptedKey = $null
    Remove-Item -LiteralPath $KeyTemporary -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $SettingsTemporary -Force -ErrorAction SilentlyContinue
}

$OldPythonPath = $env:PYTHONPATH
$OldProjectRoot = $env:PRIME_PROJECT_ROOT
$env:PYTHONPATH = $ProjectRoot
$env:PRIME_PROJECT_ROOT = $ProjectRoot

try {
    & $Python -c `
        "import os; from pathlib import Path; from prime_research import CredentialProvider, load_research_settings; root=Path(os.environ['PRIME_PROJECT_ROOT']); settings=load_research_settings(root/'data'/'prime_research'/'settings.json'); key=CredentialProvider(root/'data'/'prime_research'/'openai_key.dpapi', environ={}).load(); assert len(key) >= 20; print('Encrypted credential and settings verification: PASSED'); print('Model:', settings.model); print('Reasoning:', settings.reasoning_effort)"

    if ($LASTEXITCODE -ne 0) {
        throw "The encrypted research configuration could not be verified."
    }
}
finally {
    $env:PYTHONPATH = $OldPythonPath

    if ($null -eq $OldProjectRoot) {
        Remove-Item Env:PRIME_PROJECT_ROOT -ErrorAction SilentlyContinue
    }
    else {
        $env:PRIME_PROJECT_ROOT = $OldProjectRoot
    }
}

Write-Host ""
Write-Host "PRIME RESEARCH CONFIGURATION PASSED"
Write-Host "Credential: Windows DPAPI encrypted"
Write-Host "Settings:   $SettingsPath"
Write-Host "Reports:    $(Join-Path $ProjectRoot 'research_reports')"
Write-Host ""
Write-Host "Do not share the key or paste it into chat or logs."
Write-Host "You can now say: Research solid-state batteries and create a report."

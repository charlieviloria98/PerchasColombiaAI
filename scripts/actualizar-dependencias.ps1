<#
.SYNOPSIS
  Regenera backend\requirements*.txt (con hashes) a partir de requirements*.in.
.DESCRIPTION
  Solo considera versiones publicadas hace al menos 14 dias (Contrato de construccion).
  Usa un entorno temporal con pip-tools y pip-audit (no ensucia el venv del proyecto) y al
  final ejecuta pip-audit --strict. Revisa el diff antes de commitear.
#>
[CmdletBinding()]
param(
    [int]$MinDays = 14
)

$ErrorActionPreference = 'Stop'
$Python312 = 'C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\python.exe'
$Backend   = Join-Path (Split-Path -Parent $PSScriptRoot) 'backend'
$Tools     = Join-Path $env:TEMP 'perchas-tools-venv'
$cutoff    = (Get-Date).ToUniversalTime().AddDays(-$MinDays).ToString('yyyy-MM-ddT00:00:00Z')

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Fallo: $Exe $($Arguments -join ' ') (codigo $LASTEXITCODE)" }
}

if (-not (Test-Path (Join-Path $Tools 'Scripts\pip-compile.exe'))) {
    Invoke-Checked $Python312 @('-m', 'venv', $Tools)
    Invoke-Checked (Join-Path $Tools 'Scripts\python.exe') @('-m', 'pip', 'install', '--quiet', 'pip-tools', 'pip-audit')
}
$compile = Join-Path $Tools 'Scripts\pip-compile.exe'
$audit   = Join-Path $Tools 'Scripts\pip-audit.exe'

Push-Location $Backend
try {
    foreach ($name in 'requirements', 'requirements-dev') {
        Invoke-Checked $compile @('--generate-hashes', '--allow-unsafe', '--strip-extras',
            '--pip-args', "--uploaded-prior-to $cutoff", '--output-file', "$name.txt", "$name.in")
    }
    Invoke-Checked $audit @('--strict', '--disable-pip', '-r', 'requirements-dev.txt')
} finally {
    Pop-Location
}
Write-Host 'Dependencias regeneradas y auditadas. Revisa git diff y ejecuta pytest, ruff y mypy.' -ForegroundColor Green

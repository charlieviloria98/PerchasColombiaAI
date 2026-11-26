<#
.SYNOPSIS
  Instala Perchas Colombia AI (idempotente): venv con Python 3.12, dependencias y migraciones.
.DESCRIPTION
  Compatible con Windows PowerShell 5.1. Se puede ejecutar varias veces sin problema.
.PARAMETER Dev
  Instala tambien las dependencias de desarrollo (pytest, ruff, mypy...).
#>
[CmdletBinding()]
param(
    [switch]$Dev
)

$ErrorActionPreference = 'Stop'

$Python312 = 'C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\python.exe'
$Root      = Split-Path -Parent $PSScriptRoot
$Backend   = Join-Path $Root 'backend'
$VenvDir   = Join-Path $Backend '.venv'
$VenvPy    = Join-Path $VenvDir 'Scripts\python.exe'

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Fallo el comando: $Exe $($Arguments -join ' ') (codigo $LASTEXITCODE)"
    }
}

Write-Host '== Perchas Colombia AI: instalacion ==' -ForegroundColor Cyan

# 1. Python 3.12 exacto (no se usa ningun otro Python).
if (-not (Test-Path -LiteralPath $Python312)) {
    throw "No se encontro Python 3.12 en $Python312"
}

# 2. Entorno virtual (se recrea solo si no es 3.12).
$recreate = $false
if (Test-Path -LiteralPath $VenvPy) {
    $version = (& $VenvPy --version) 2>&1
    if ("$version" -notmatch '^Python 3\.12\.') { $recreate = $true }
} else {
    $recreate = $true
}
if ($recreate) {
    if (Test-Path -LiteralPath $VenvDir) {
        Write-Host 'Recreando el entorno virtual...'
        Remove-Item -LiteralPath $VenvDir -Recurse -Force
    }
    Write-Host 'Creando el entorno virtual (backend\.venv)...'
    Invoke-Checked $Python312 @('-m', 'venv', $VenvDir)
} else {
    Write-Host 'Entorno virtual existente: OK'
}

# 3. Dependencias con versiones fijadas.
$req = if ($Dev) { 'requirements-dev.txt' } else { 'requirements.txt' }
Write-Host "Instalando dependencias ($req)..."
Invoke-Checked $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '--quiet',
    '-r', (Join-Path $Backend $req))

# 4. Migraciones de la base de datos (crea %LOCALAPPDATA%\PerchasColombiaAI si hace falta).
Write-Host 'Aplicando migraciones...'
Push-Location $Backend
try {
    Invoke-Checked $VenvPy @('-m', 'alembic', 'upgrade', 'head')
} finally {
    Pop-Location
}

Write-Host 'Instalacion completada. Inicia con: .\scripts\Iniciar-Perchas.ps1' -ForegroundColor Green

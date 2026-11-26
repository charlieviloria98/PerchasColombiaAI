<#
.SYNOPSIS
  Puerta de calidad y seguridad reproducible de Perchas Colombia AI (ADR-019, F1-13).
.DESCRIPTION
  Ejecuta TODAS las comprobaciones en orden (no se detiene en la primera) y termina con codigo
  distinto de 0 si alguna falla:
    1. Escaner de secretos propio (scripts\hooks\secret_scan.py --all)
    2. gitleaks git (historial completo)
    3. gitleaks dir (arbol de trabajo)
    4. ruff check
    5. ruff format --check
    6. mypy (strict)
    7. bandit -r app
    8. pip-audit de requirements.txt
    9. pip-audit de requirements-dev.txt
   10. pytest
  Requiere el entorno de desarrollo (.\scripts\install.ps1 -Dev), gitleaks y conexion a Internet
  (pip-audit consulta la base de vulnerabilidades). Sin gitleaks falla: no se omite.
#>
[CmdletBinding()]
param(
    # Omite pytest (para ejecuciones rapidas). Por defecto se ejecuta todo.
    [switch]$SinPruebas
)

$ErrorActionPreference = 'Continue'
$Root    = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Py      = Join-Path $Backend '.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'   # bandit/pip-audit imprimen caracteres Unicode

if (-not (Test-Path -LiteralPath $Py)) {
    Write-Host 'No existe backend\.venv. Ejecuta .\scripts\install.ps1 -Dev' -ForegroundColor Red
    exit 1
}

function Find-Gitleaks {
    $cmd = Get-Command gitleaks -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $pkgs = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    if (Test-Path -LiteralPath $pkgs) {
        $hit = Get-ChildItem -LiteralPath $pkgs -Filter 'gitleaks.exe' -Recurse -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

$Gitleaks = Find-Gitleaks
$GitleaksConfig = Join-Path $Root '.gitleaks.toml'
$results = New-Object System.Collections.Generic.List[object]

function Invoke-Step {
    param([string]$Name, [string]$WorkDir, [scriptblock]$Command)
    Write-Host ''
    Write-Host "=== $Name ===" -ForegroundColor Cyan
    Push-Location $WorkDir
    $code = 1
    try {
        & $Command
        $code = $LASTEXITCODE
    } catch {
        Write-Host $_.Exception.Message -ForegroundColor Red
    } finally {
        Pop-Location
    }
    $ok = ($code -eq 0)
    $results.Add([pscustomobject]@{ Paso = $Name; Resultado = $(if ($ok) { 'OK' } else { "FALLO ($code)" }) })
}

Invoke-Step '1. Escaner de secretos propio' $Root { & $Py (Join-Path $Root 'scripts\hooks\secret_scan.py') --all }

if ($Gitleaks) {
    Invoke-Step '2. gitleaks git (historial)' $Root { & $Gitleaks git --redact --no-banner --config $GitleaksConfig $Root }
    Invoke-Step '3. gitleaks dir (arbol)' $Root { & $Gitleaks dir --redact --no-banner --config $GitleaksConfig $Root }
} else {
    Write-Host 'gitleaks no esta instalado (winget install Gitleaks.Gitleaks). Es obligatorio.' -ForegroundColor Red
    $results.Add([pscustomobject]@{ Paso = '2. gitleaks git (historial)'; Resultado = 'FALLO (no instalado)' })
    $results.Add([pscustomobject]@{ Paso = '3. gitleaks dir (arbol)'; Resultado = 'FALLO (no instalado)' })
}

Invoke-Step '4. ruff check'          $Backend { & $Py -m ruff check . }
Invoke-Step '5. ruff format --check' $Backend { & $Py -m ruff format --check . }
Invoke-Step '6. mypy --strict'       $Backend { & $Py -m mypy app }
Invoke-Step '7. bandit -r app'       $Backend { & $Py -m bandit -c pyproject.toml -r app -q }
Invoke-Step '8. pip-audit requirements.txt'     $Backend { & $Py -m pip_audit --strict --disable-pip -r requirements.txt }
Invoke-Step '9. pip-audit requirements-dev.txt' $Backend { & $Py -m pip_audit --strict --disable-pip -r requirements-dev.txt }
if ($SinPruebas) {
    Write-Host 'AVISO: -SinPruebas omite pytest; no es una verificacion completa.' -ForegroundColor Yellow
} else {
    Invoke-Step '10. pytest' $Backend { & $Py -m pytest -q -p no:warnings }
}

Write-Host ''
Write-Host '=== Resumen ===' -ForegroundColor Cyan
$results | Format-Table -AutoSize | Out-String | Write-Host
$failed = @($results | Where-Object { $_.Resultado -ne 'OK' })
if ($failed.Count -gt 0 -or $SinPruebas) {
    Write-Host "VERIFICACION FALLIDA: $($failed.Count) paso(s) con error." -ForegroundColor Red
    exit 1
}
Write-Host 'VERIFICACION CORRECTA: todos los pasos en verde.' -ForegroundColor Green
exit 0

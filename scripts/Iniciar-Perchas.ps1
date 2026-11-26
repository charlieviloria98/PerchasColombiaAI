<#
.SYNOPSIS
  Inicia el backend de Perchas Colombia AI en 127.0.0.1 y abre el panel en el navegador.
.DESCRIPTION
  Compatible con Windows PowerShell 5.1. El servidor solo escucha en 127.0.0.1.
  Cierra esta ventana o pulsa Ctrl+C para detener la aplicacion.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'

$Root    = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$VenvDir = Join-Path $Backend '.venv'
$VenvPy  = Join-Path $VenvDir 'Scripts\python.exe'

if (-not (Test-Path -LiteralPath $VenvPy)) {
    throw 'No existe el entorno virtual. Ejecuta primero: .\scripts\install.ps1'
}

# Activar el venv (equivalente a Activate.ps1, sin depender de la politica de ejecucion).
$env:VIRTUAL_ENV = $VenvDir
$env:Path = (Join-Path $VenvDir 'Scripts') + ';' + $env:Path

$port = 8765
if ($env:PERCHAS_PORT) { $port = [int]$env:PERCHAS_PORT }
$url = "http://127.0.0.1:$port"

function Test-Health {
    try {
        $r = Invoke-WebRequest -Uri "$url/api/health" -UseBasicParsing -TimeoutSec 2
        return ($r.StatusCode -eq 200)
    } catch {
        return $false
    }
}

if (Test-Health) {
    Write-Host "Perchas ya esta en ejecucion en $url" -ForegroundColor Yellow
    Start-Process $url
    return
}

Write-Host "Iniciando Perchas Colombia AI en $url ..." -ForegroundColor Cyan
$proc = Start-Process -FilePath $VenvPy -ArgumentList @('-m', 'app.main') `
    -WorkingDirectory $Backend -NoNewWindow -PassThru
try {
    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        if ($proc.HasExited) { throw "El backend se detuvo al arrancar (codigo $($proc.ExitCode))." }
        if (Test-Health) { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { throw 'El backend no respondio a tiempo.' }

    Write-Host "Listo. Abriendo $url  (Ctrl+C para detener)" -ForegroundColor Green
    Start-Process $url
    Wait-Process -Id $proc.Id
} finally {
    if ($proc -and -not $proc.HasExited) {
        Stop-Process -Id $proc.Id -Force
    }
}

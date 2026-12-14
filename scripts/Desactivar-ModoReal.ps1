<#
.SYNOPSIS
  Vuelve UNA red a modo simulador (ADR-024). No pide frase: es la direccion segura.
.DESCRIPTION
  Compatible con Windows PowerShell 5.1. La aplicacion debe estar cerrada; si esta abierta,
  use el boton de volver a simulador del panel (Conexiones). El cambio queda auditado.
.PARAMETER Red
  facebook, instagram, whatsapp o tiktok.
.EXAMPLE
  .\scripts\Desactivar-ModoReal.ps1 -Red facebook
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('facebook', 'instagram', 'whatsapp', 'tiktok')]
    [string]$Red,
    # Etapa 2: numero del cliente (pantalla Clientes). 1 = Perchas Colombia.
    [ValidateRange(1, 1000000)]
    [int]$Cliente = 1
)

$ErrorActionPreference = 'Stop'
$Root   = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$VenvPy = Join-Path $Backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $VenvPy)) { throw 'No existe el entorno virtual. Ejecute primero: .\scripts\install.ps1' }

$env:VIRTUAL_ENV = Join-Path $Backend '.venv'
Push-Location $Backend
try {
    & $VenvPy -m app.tools.real_mode deactivate --red $Red --cliente $Cliente
    exit $LASTEXITCODE
} finally {
    Pop-Location
}

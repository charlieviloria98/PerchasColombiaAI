<#
.SYNOPSIS
  Activa el MODO REAL de UNA red (ADR-024). Solo lo puede hacer el dueño, en esta consola.
.DESCRIPTION
  Compatible con Windows PowerShell 5.1. Por defecto Perchas trabaja en modo simulador: no
  publica nada en redes reales. Este script explica qué significa el modo real y, solo si usted
  escribe la frase exacta "ACTIVAR <RED> EN REAL" en esta consola, lo activa para esa red.

  - La frase NUNCA se acepta por parametro: se escribe a mano y la comprueba el programa de Python.
  - La aplicacion debe estar CERRADA (el panel no puede activar el modo real, a proposito).
  - El cambio queda en la auditoria firmada (HMAC) de la base de datos.
  - Cada publicacion sigue exigiendo su aprobacion en el panel; los limites diarios siguen vigentes.
.PARAMETER Red
  facebook, instagram, whatsapp o tiktok.
.EXAMPLE
  .\scripts\Activar-ModoReal.ps1 -Red facebook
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
if (-not [Environment]::UserInteractive -or [Console]::IsInputRedirected) {
    throw 'Este script solo funciona en una consola interactiva (no por tuberia ni automatizado).'
}

Write-Host ''
Write-Host "== MODO REAL: $($Red.ToUpper()) ==" -ForegroundColor Yellow
Write-Host 'Por defecto Perchas esta en MODO SIMULADOR: nada sale a sus redes reales.'
Write-Host "Si sigue, lo que usted apruebe para $Red se publicara DE VERDAD en la cuenta real"
Write-Host '(en WhatsApp y TikTok se deja el paquete listo en Drive para publicar a mano).'
Write-Host 'Seguiran vigentes: aprobacion de cada publicacion y limites diarios.'
Write-Host 'Puede volver a simulador con .\scripts\Desactivar-ModoReal.ps1 o desde el panel.'
Write-Host ''

$env:VIRTUAL_ENV = Join-Path $Backend '.venv'
Push-Location $Backend
try {
    & $VenvPy -m app.tools.real_mode activate --red $Red --cliente $Cliente
    exit $LASTEXITCODE
} finally {
    Pop-Location
}

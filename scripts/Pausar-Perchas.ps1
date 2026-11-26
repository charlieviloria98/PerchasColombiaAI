<#
.SYNOPSIS
  Pausa de emergencia de Perchas Colombia AI (T-42, F2-04).
.DESCRIPTION
  Crea el archivo centinela PAUSA en la carpeta de datos
  (%LOCALAPPDATA%\PerchasColombiaAI\data\PAUSA). El motor lo comprueba justo antes de cada
  publicacion y NO publica mientras exista, aunque el panel no responda.
  Para reanudar: ejecute este script con -Reanudar (o borre el archivo) y luego pulse
  "Reanudar" en el panel.
#>
[CmdletBinding()]
param([switch]$Reanudar)

$ErrorActionPreference = 'Stop'
$Data = Join-Path $env:LOCALAPPDATA 'PerchasColombiaAI\data'
$Sentinel = Join-Path $Data 'PAUSA'

if ($Reanudar) {
    if (Test-Path $Sentinel) { Remove-Item $Sentinel -Force }
    Write-Host 'Archivo PAUSA eliminado. Reanude la automatizacion desde el panel.'
}
else {
    New-Item -ItemType Directory -Force -Path $Data | Out-Null
    New-Item -ItemType File -Force -Path $Sentinel | Out-Null
    Write-Host 'Perchas en PAUSA: no se publicara nada mientras exista el archivo PAUSA.'
}

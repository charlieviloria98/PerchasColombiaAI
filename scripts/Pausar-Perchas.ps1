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
$Root = Join-Path $env:LOCALAPPDATA 'PerchasColombiaAI'
# Etapa 2 (multicliente): cada cliente tiene su carpeta clientes\<id>\data con su propio motor.
# La pausa de emergencia aplica a TODOS: Perchas (data) y cada cliente.
$DataDirs = @(Join-Path $Root 'data')
$ClientsDir = Join-Path $Root 'clientes'
if (Test-Path -LiteralPath $ClientsDir) {
    $DataDirs += Get-ChildItem -LiteralPath $ClientsDir -Directory |
        Where-Object { $_.Name -match '^\d+$' } |
        ForEach-Object { Join-Path $_.FullName 'data' }
}

foreach ($Data in $DataDirs) {
    $Sentinel = Join-Path $Data 'PAUSA'
    if ($Reanudar) {
        if (Test-Path -LiteralPath $Sentinel) { Remove-Item -LiteralPath $Sentinel -Force }
    }
    else {
        New-Item -ItemType Directory -Force -Path $Data | Out-Null
        New-Item -ItemType File -Force -Path $Sentinel | Out-Null
    }
}
if ($Reanudar) {
    Write-Host 'Archivos PAUSA eliminados. Reanude la automatizacion desde el panel de cada cliente.'
}
else {
    Write-Host "PAUSA en $($DataDirs.Count) carpeta(s): no se publicara nada mientras existan los archivos PAUSA."
}

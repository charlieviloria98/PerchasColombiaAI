<#
.SYNOPSIS
  Registra (o reactiva) un administrador de la plataforma que entra con su cuenta de Google.
.DESCRIPTION
  Login multicliente. No hay contrasenas: el correo registrado aqui entra en /login con
  "Continuar con Google". Use este script para crear el PRIMER administrador o para recuperar
  el acceso si el unico administrador quedo desactivado. Puede ejecutarse con Perchas abierto.
  El cambio queda en la auditoria encadenada.

  Ejemplos:
    .\scripts\Crear-Administrador.ps1 -Correo nombre@gmail.com -Nombre "Su nombre"
    .\scripts\Crear-Administrador.ps1 -Correo nombre@gmail.com -Reactivar
    .\scripts\Crear-Administrador.ps1 -Listar
#>
[CmdletBinding(DefaultParameterSetName = 'Crear')]
param(
    [Parameter(ParameterSetName = 'Crear', Mandatory = $true)]
    [Parameter(ParameterSetName = 'Reactivar', Mandatory = $true)]
    [string]$Correo,
    [Parameter(ParameterSetName = 'Crear')]
    [string]$Nombre,
    [Parameter(ParameterSetName = 'Reactivar', Mandatory = $true)]
    [switch]$Reactivar,
    [Parameter(ParameterSetName = 'Listar', Mandatory = $true)]
    [switch]$Listar
)

$ErrorActionPreference = 'Stop'
$Root    = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$VenvPy  = Join-Path $Backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $VenvPy)) {
    throw 'No existe el entorno virtual. Ejecuta primero: .\scripts\install.ps1'
}

$toolArgs = @('-m', 'app.tools.usuarios')
switch ($PSCmdlet.ParameterSetName) {
    'Listar'    { $toolArgs += 'listar' }
    'Reactivar' { $toolArgs += @('activar-admin', '--correo', $Correo) }
    default {
        $toolArgs += @('crear-admin', '--correo', $Correo)
        if ($Nombre) { $toolArgs += @('--nombre', $Nombre) }
    }
}

Push-Location $Backend
try {
    & $VenvPy @toolArgs
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code

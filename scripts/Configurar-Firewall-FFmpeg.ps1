<#
.SYNOPSIS
  Bloquea en Windows Defender Firewall toda conexion de red de ffmpeg.exe y ffprobe.exe (P-02).
.DESCRIPTION
  Crea (de forma idempotente) cuatro reglas de bloqueo, de SALIDA y de ENTRADA, para las rutas
  reales de ffmpeg.exe y ffprobe.exe que usa Perchas Colombia AI. El procesador multimedia ya
  pasa "-protocol_whitelist file" a las dos herramientas; estas reglas son una segunda barrera
  por si un archivo malicioso lograra abrir red.

  Rutas, por orden de preferencia:
    1. -RutaFFmpeg / -RutaFFprobe.
    2. El archivo de huellas de la instalacion (<datos>\config\ffmpeg-sha256.json, lo genera
       "python -m app.media.toolpin --registrar"): son las rutas que el backend ejecuta.
    3. PERCHAS_FFMPEG_DIR, el PATH y la carpeta de enlaces de WinGet (se resuelve el enlace).

  Crear o corregir reglas requiere una consola de PowerShell abierta como ADMINISTRADOR.
  Con -Comprobar solo informa el estado (no cambia nada y no necesita administrador).

  Codigos de salida: 0 = reglas correctas (o creadas); 1 = faltan o son distintas (-Comprobar);
  2 = no se encontro FFmpeg o falta permiso de administrador.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\Configurar-Firewall-FFmpeg.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\Configurar-Firewall-FFmpeg.ps1 -Comprobar
#>
[CmdletBinding()]
param(
    [switch]$Comprobar,
    [string]$RutaFFmpeg,
    [string]$RutaFFprobe
)

$ErrorActionPreference = 'Stop'
$Group = 'Perchas Colombia AI - FFmpeg'

$DataDir = Join-Path $env:LOCALAPPDATA 'PerchasColombiaAI'
if ($env:PERCHAS_DATA_DIR) { $DataDir = $env:PERCHAS_DATA_DIR }
$PinFile = Join-Path $DataDir 'config\ffmpeg-sha256.json'

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Resolve-RealPath([string]$Path) {
    $item = Get-Item -LiteralPath $Path -ErrorAction Stop
    $target = $item.Target
    if ($target) {
        $first = @($target)[0]
        if (-not [System.IO.Path]::IsPathRooted($first)) {
            $first = Join-Path (Split-Path -Parent $item.FullName) $first
        }
        return [System.IO.Path]::GetFullPath($first)
    }
    return $item.FullName
}

function Find-Tool([string]$Name) {
    if (Test-Path -LiteralPath $PinFile) {
        try {
            $pins = Get-Content -LiteralPath $PinFile -Raw -Encoding UTF8 | ConvertFrom-Json
            $route = $pins.herramientas.$Name.ruta
            if ($route -and (Test-Path -LiteralPath $route)) { return Resolve-RealPath $route }
        } catch {
            Write-Host "  Aviso: no se pudo leer $PinFile ($($_.Exception.Message))" -ForegroundColor Yellow
        }
    }
    $dirs = New-Object System.Collections.Generic.List[string]
    if ($env:PERCHAS_FFMPEG_DIR) { $dirs.Add($env:PERCHAS_FFMPEG_DIR) }
    foreach ($p in ($env:PATH -split ';')) {
        if ($p -and [System.IO.Path]::IsPathRooted($p)) { $dirs.Add($p) }
    }
    $dirs.Add((Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links'))
    foreach ($d in $dirs) {
        $candidate = Join-Path $d "$Name.exe"
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return Resolve-RealPath $candidate }
    }
    return $null
}

function Get-RuleState([string]$RuleName, [string]$Program, [string]$Direction) {
    $rule = Get-NetFirewallRule -Name $RuleName -ErrorAction SilentlyContinue
    if (-not $rule) { return 'FALTA' }
    $app = $rule | Get-NetFirewallApplicationFilter
    $ok = ($rule.Enabled -eq 'True') -and ($rule.Action -eq 'Block') -and
          ($rule.Direction -eq $Direction) -and ($app.Program -ieq $Program)
    if ($ok) { return 'OK' }
    return 'DISTINTA'
}

$tools = [ordered]@{}
$tools['ffmpeg'] = $(if ($RutaFFmpeg) { Resolve-RealPath $RutaFFmpeg } else { Find-Tool 'ffmpeg' })
$tools['ffprobe'] = $(if ($RutaFFprobe) { Resolve-RealPath $RutaFFprobe } else { Find-Tool 'ffprobe' })
foreach ($name in @($tools.Keys)) {
    if (-not $tools[$name]) {
        Write-Host "No se encontro $name.exe. Instale FFmpeg (winget install Gyan.FFmpeg) o use -Ruta$name." -ForegroundColor Red
        exit 2
    }
}

$isAdmin = Test-IsAdmin
if (-not $Comprobar -and -not $isAdmin) {
    Write-Host 'Crear las reglas del firewall requiere permisos de administrador.' -ForegroundColor Yellow
    Write-Host 'Abra "Windows PowerShell" con clic derecho > "Ejecutar como administrador" y ejecute:'
    Write-Host "  powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    Write-Host 'Para solo revisar el estado (sin cambios ni administrador) agregue -Comprobar.'
    exit 2
}

$bad = 0
foreach ($name in $tools.Keys) {
    $program = $tools[$name]
    foreach ($direction in 'Outbound', 'Inbound') {
        $suffix = $(if ($direction -eq 'Outbound') { 'salida' } else { 'entrada' })
        $ruleName = "PerchasColombiaAI-$name-$direction"
        $state = Get-RuleState $ruleName $program $direction
        if ($Comprobar) {
            $color = $(if ($state -eq 'OK') { 'Green' } else { 'Red' })
            Write-Host ("  [{0}] {1} ({2}): {3}" -f $state, "$name.exe", $suffix, $program) -ForegroundColor $color
            if ($state -ne 'OK') { $bad++ }
            continue
        }
        if ($state -eq 'OK') {
            Write-Host "  [OK] Ya existe: bloquear $name.exe ($suffix)" -ForegroundColor Green
            continue
        }
        if ($state -eq 'DISTINTA') { Remove-NetFirewallRule -Name $ruleName }
        New-NetFirewallRule -Name $ruleName `
            -DisplayName "Perchas Colombia AI - bloquear $name.exe ($suffix)" `
            -Description 'P-02: FFmpeg/FFprobe no deben usar la red (solo archivos locales).' `
            -Group $Group -Direction $direction -Action Block -Program $program `
            -Profile Any -Enabled True | Out-Null
        Write-Host "  [CREADA] Bloquear $name.exe ($suffix): $program" -ForegroundColor Green
    }
}

if ($Comprobar) {
    if ($bad -eq 0) {
        Write-Host 'Comprobar: las 4 reglas de bloqueo de FFmpeg/FFprobe estan activas.' -ForegroundColor Green
        exit 0
    }
    Write-Host "Comprobar: faltan o difieren $bad regla(s). Ejecute este script como administrador sin -Comprobar." -ForegroundColor Yellow
    exit 1
}
Write-Host 'Reglas de firewall de FFmpeg/FFprobe listas.' -ForegroundColor Green
exit 0

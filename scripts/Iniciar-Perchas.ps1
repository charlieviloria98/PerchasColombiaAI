<#
.SYNOPSIS
  Inicia el backend de Perchas Colombia AI en 127.0.0.1 y abre el panel en una ventana propia.
.DESCRIPTION
  Compatible con Windows PowerShell 5.1. El servidor solo escucha en 127.0.0.1.

  Seguridad (ADR-016, T-03, T-04, T-05):
  1. El backend genera un token de arranque de un solo uso (caduca a los 120 s) y lo deja en
     %LOCALAPPDATA%\PerchasColombiaAI\run\bootstrap.token (ACL solo del usuario actual).
  2. Este lanzador comprueba que el proceso que posee el puerto es el que el mismo inicio
     (anti port-squatting), lee el token, BORRA el archivo y abre
     http://127.0.0.1:<puerto>/bootstrap?t=<token>; el backend lo canjea por una cookie de
     sesion HttpOnly y redirige a "/".
  3. El panel se abre en una ventana de aplicacion de Microsoft Edge con un PERFIL DEDICADO y
     sin extensiones (%LOCALAPPDATA%\PerchasColombiaAI\navegador), para que extensiones como
     Claude in Chrome no puedan operar el panel. Si Edge no esta instalado se usa el navegador
     predeterminado y se avisa de que esa proteccion no aplica.

  Login multicliente: normalmente se abre la pantalla de inicio de sesion (/login) y se entra
  con "Continuar con Google". El token de arranque se borra sin usarse.
  Con -Emergencia se usa el token de arranque: abre una sesion de ADMINISTRADOR sin Google
  (por ejemplo, si Google falla o aun no hay administrador). Queda en la auditoria.

  Cierra esta ventana o pulsa Ctrl+C para detener la aplicacion.
.PARAMETER Emergencia
  Entra como administrador sin Google (acceso de emergencia local).
#>
[CmdletBinding()]
param(
    [switch]$Emergencia
)

$ErrorActionPreference = 'Stop'

$Root    = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$VenvDir = Join-Path $Backend '.venv'
$VenvPy  = Join-Path $VenvDir 'Scripts\python.exe'
. (Join-Path $PSScriptRoot 'Perchas-Lib.ps1')

if (-not (Test-Path -LiteralPath $VenvPy)) {
    throw 'No existe el entorno virtual. Ejecuta primero: .\scripts\install.ps1'
}

# Activar el venv (equivalente a Activate.ps1, sin depender de la politica de ejecucion).
$env:VIRTUAL_ENV = $VenvDir
$env:Path = (Join-Path $VenvDir 'Scripts') + ';' + $env:Path

$port = 8765
if ($env:PERCHAS_PORT) { $port = [int]$env:PERCHAS_PORT }
$url = "http://127.0.0.1:$port"

$DataDir = Join-Path $env:LOCALAPPDATA 'PerchasColombiaAI'
if ($env:PERCHAS_DATA_DIR) { $DataDir = $env:PERCHAS_DATA_DIR }
$TokenFile  = Join-Path $DataDir 'run\bootstrap.token'
$BrowserDir = Join-Path $DataDir 'navegador'

function Test-Health {
    try {
        $r = Invoke-WebRequest -Uri "$url/api/health" -UseBasicParsing -TimeoutSec 2
        return ($r.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Find-Edge {
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'),
        (Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'),
        (Join-Path $env:LOCALAPPDATA 'Microsoft\Edge\Application\msedge.exe')
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c)) { return $c }
    }
    $reg = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe'
    if (Test-Path $reg) {
        $p = (Get-ItemProperty $reg).'(default)'
        if ($p -and (Test-Path -LiteralPath $p)) { return $p }
    }
    return $null
}

# Abre el panel en una ventana de Edge con perfil dedicado (o en el navegador predeterminado).
function Open-Panel {
    param([string]$TargetUrl)
    $edge = Find-Edge
    if ($edge) {
        New-Item -ItemType Directory -Force -Path $BrowserDir | Out-Null
        $edgeArgs = @(
            "--app=$TargetUrl",
            "--user-data-dir=`"$BrowserDir`"",
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-extensions'
        )
        Start-Process -FilePath $edge -ArgumentList ($edgeArgs -join ' ')
    } else {
        Write-Host 'AVISO: no se encontro Microsoft Edge. Se abre el navegador predeterminado, que' -ForegroundColor Yellow
        Write-Host '       puede tener extensiones (p. ej. Claude in Chrome) capaces de operar el panel.' -ForegroundColor Yellow
        Write-Host '       Instala Edge o bloquea 127.0.0.1 y localhost en esas extensiones.' -ForegroundColor Yellow
        Start-Process $TargetUrl
    }
}

# PID del proceso que escucha en 127.0.0.1:<puerto> (o $null).
function Get-PortOwnerPid {
    try {
        $c = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort $port -State Listen -ErrorAction Stop |
            Select-Object -First 1
        if ($c) { return [int]$c.OwningProcess }
    } catch { }
    return $null
}

# El venv de Windows lanza el python.exe real como proceso hijo: se acepta el PID propio o un descendiente.
function Test-OwnedByUs {
    param([int]$OwnerPid, [int]$RootPid)
    $current = $OwnerPid
    for ($i = 0; $i -lt 4 -and $current; $i++) {
        if ($current -eq $RootPid) { return $true }
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$current" -ErrorAction SilentlyContinue
        if (-not $p) { return $false }
        $current = [int]$p.ParentProcessId
    }
    return $false
}

if (Test-Health) {
    # M-03 / T-04: antes de abrir nada se comprueba que quien responde es NUESTRO backend.
    $owner = Get-PortOwnerPid
    if (-not (Test-PortOwnerIsOurBackend -OwnerPid $owner -VenvPython $VenvPy)) {
        Write-Host "Otro programa esta usando el puerto $port (PID $owner) y no es Perchas. No se abre el panel por seguridad." -ForegroundColor Red
        Write-Host 'Cierra ese programa (o cambia PERCHAS_PORT) e intentalo de nuevo.' -ForegroundColor Red
        exit 1
    }
    Write-Host "Perchas ya esta en ejecucion en $url" -ForegroundColor Yellow
    if ($Emergencia) {
        Write-Host 'El acceso de emergencia solo funciona al iniciar Perchas: cierra Perchas (Ctrl+C en su ventana) y vuelve a ejecutar con -Emergencia.' -ForegroundColor Yellow
    }
    Write-Host 'Abriendo la ventana del panel (inicie sesion con Google si se lo pide).' -ForegroundColor Yellow
    Open-Panel "$url/login"
    return
}

# Un token viejo de una ejecucion anterior nunca debe reutilizarse.
Remove-Item -LiteralPath $TokenFile -Force -ErrorAction SilentlyContinue

Write-Host "Iniciando Perchas Colombia AI en $url ..." -ForegroundColor Cyan
$proc = Start-Process -FilePath $VenvPy -ArgumentList @('-m', 'app.main') `
    -WorkingDirectory $Backend -NoNewWindow -PassThru
try {
    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        if ($proc.HasExited) { throw "El backend se detuvo al arrancar (codigo $($proc.ExitCode))." }
        if ((Test-Path -LiteralPath $TokenFile) -and (Test-Health)) { $ready = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $ready) { throw 'El backend no respondio a tiempo.' }

    # Anti port-squatting (T-04): el puerto debe pertenecer al proceso que acabamos de iniciar.
    $owner = Get-PortOwnerPid
    if (-not $owner -or -not (Test-OwnedByUs -OwnerPid $owner -RootPid $proc.Id)) {
        Remove-Item -LiteralPath $TokenFile -Force -ErrorAction SilentlyContinue
        throw "El puerto $port lo ocupa otro programa (PID $owner). No se abre el navegador por seguridad."
    }

    # Leer el token y borrar el archivo de inmediato.
    $token = (Get-Content -LiteralPath $TokenFile -Raw).Trim()
    Remove-Item -LiteralPath $TokenFile -Force
    if ($token -notmatch '^[A-Za-z0-9_\-]{20,}$') { throw 'El token de arranque no tiene el formato esperado.' }

    if ($Emergencia) {
        Write-Host 'ACCESO DE EMERGENCIA: se abre el panel como administrador sin Google (queda en la auditoria).' -ForegroundColor Yellow
        Write-Host 'Listo. Abriendo el panel  (Ctrl+C para detener)' -ForegroundColor Green
        Open-Panel "$url/bootstrap?t=$token"
    } else {
        Write-Host 'Listo. Abriendo la pantalla de inicio de sesion  (Ctrl+C para detener)' -ForegroundColor Green
        Open-Panel "$url/login"
    }
    $token = $null
    Wait-Process -Id $proc.Id
} finally {
    Remove-Item -LiteralPath $TokenFile -Force -ErrorAction SilentlyContinue
    if ($proc -and -not $proc.HasExited) {
        # /T mata tambien al proceso hijo (el venv lanza el python.exe real como hijo).
        & "$env:SystemRoot\System32\taskkill.exe" /PID $proc.Id /T /F | Out-Null
    }
}

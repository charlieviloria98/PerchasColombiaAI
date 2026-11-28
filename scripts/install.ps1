<#
.SYNOPSIS
  Instala Perchas Colombia AI (idempotente): venv con Python 3.12, dependencias (con hashes),
  permisos de la carpeta de datos, comprobacion del equipo y migraciones.
.DESCRIPTION
  Compatible con Windows PowerShell 5.1. Se puede ejecutar varias veces sin problema.
  Las comprobaciones del equipo (BitLocker, contrasena, LocalDumps, firewall) AVISAN pero no
  bloquean la instalacion (C-10, F1-12). La regla de firewall requiere ejecutar como
  administrador; sin privilegios solo se muestra el comando a ejecutar.
.PARAMETER Dev
  Instala tambien las dependencias de desarrollo (pytest, ruff, mypy...).
.PARAMETER Comprobar
  Modo de solo lectura: revisa Python, Node, FFmpeg/FFprobe, el panel compilado y los accesos
  directos, informa y termina SIN cambiar nada (codigo 0 si todo esta listo, 1 si falta algo).
.PARAMETER SinPanel
  No compila el panel (npm ci + npm run build). Util si ya esta compilado.
.NOTES
  Ademas compila el panel (frontend\dist, que el backend sirve en "/"), verifica FFmpeg y FFprobe
  (PATH, WinGet o PERCHAS_FFMPEG_DIR) y crea en el Escritorio los accesos "Perchas Colombia AI"
  (se recrea en cada ejecucion; PERCHAS_DESKTOP_DIR cambia la carpeta). El antiguo acceso
  "Pausar Perchas" se elimina: la pausa se hace con el boton del panel.
#>
[CmdletBinding()]
param(
    [switch]$Dev,
    [switch]$Comprobar,
    [switch]$SinPanel
)

$ErrorActionPreference = 'Stop'

$Python312 = 'C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\python.exe'
$Root      = Split-Path -Parent $PSScriptRoot
$Backend   = Join-Path $Root 'backend'
$VenvDir   = Join-Path $Backend '.venv'
$VenvPy    = Join-Path $VenvDir 'Scripts\python.exe'

$Port = 8765
if ($env:PERCHAS_PORT) { $Port = [int]$env:PERCHAS_PORT }
$DataDir = Join-Path $env:LOCALAPPDATA 'PerchasColombiaAI'
if ($env:PERCHAS_DATA_DIR) { $DataDir = $env:PERCHAS_DATA_DIR }
$FirewallRuleName = "Perchas - bloquear entrada $Port"

$script:Warnings = New-Object System.Collections.Generic.List[string]
function Add-Warn {
    param([string]$Message)
    $script:Warnings.Add($Message)
    Write-Host "  [AVISO] $Message" -ForegroundColor Yellow
}
function Write-Ok {
    param([string]$Message)
    Write-Host "  [OK] $Message" -ForegroundColor Green
}

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Fallo el comando: $Exe $($Arguments -join ' ') (codigo $LASTEXITCODE)"
    }
}

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

# --- Comprobaciones del equipo (C-10): avisan, nunca bloquean -------------------------------

# BitLocker en la unidad del sistema, sin privilegios (propiedad de shell). 1 = proteccion activa.
function Test-BitLocker {
    try {
        $drive = $env:SystemDrive
        $value = (New-Object -ComObject Shell.Application).NameSpace("$drive\").Self.ExtendedProperty('System.Volume.BitLockerProtection')
        if ($value -eq 1) { Write-Ok "BitLocker activo en $drive" }
        else { Add-Warn "BitLocker NO esta activo en $drive (estado $value). Sin cifrado de disco, quien tenga el equipo fisicamente puede leer los datos. Activalo en Panel de control > Cifrado de unidad BitLocker." }
    } catch {
        Add-Warn 'No se pudo comprobar BitLocker (se requiere comprobarlo a mano: manage-bde -status C:).'
    }
}

# La cuenta debe tener contrasena (o PIN): DPAPI/Administrador de credenciales no protege sin ella.
# Se intenta un inicio de sesion de red con contrasena vacia: el codigo 1326 (clave incorrecta)
# significa que HAY contrasena; exito o 1327 (cuenta restringida) significa que esta vacia.
# Cuenta como un intento fallido en el registro de seguridad (inofensivo con el umbral por defecto).
function Test-WindowsPassword {
    try {
        if (-not ('Perchas.NativeLogon' -as [type])) {
            Add-Type -Namespace Perchas -Name NativeLogon -ErrorAction Stop -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("advapi32.dll", SetLastError = true, CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
public static extern bool LogonUser(string user, string domain, string pass, int logonType, int provider, out System.IntPtr token);
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern bool CloseHandle(System.IntPtr handle);
'@
        }
        $token = [IntPtr]::Zero
        $ok = [Perchas.NativeLogon]::LogonUser($env:USERNAME, $env:COMPUTERNAME, '', 3, 0, [ref]$token)
        $err = [System.Runtime.InteropServices.Marshal]::GetLastWin32Error()
        if ($ok) { [void][Perchas.NativeLogon]::CloseHandle($token) }
        if ($ok -or $err -eq 1327) {
            Add-Warn "La cuenta '$($env:USERNAME)' NO tiene contrasena. Ponle una contrasena o PIN: sin ella el Administrador de credenciales no protege los secretos."
        } elseif ($err -eq 1326) {
            Write-Ok 'La cuenta de Windows tiene contrasena o PIN'
        } else {
            Add-Warn "No se pudo determinar si la cuenta tiene contrasena (codigo $err). Comprobalo a mano."
        }
    } catch {
        Add-Warn 'No se pudo comprobar la contrasena de la cuenta. Comprueba a mano que tiene contrasena o PIN.'
    }
}

# T-15: sin volcados de memoria (WER LocalDumps) de python.exe.
function Test-LocalDumps {
    $key = 'HKLM:\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps\python.exe'
    if (Test-Path $key) {
        Add-Warn "Existe ${key}: Windows guardaria volcados de memoria de python.exe con secretos. Elimina esa clave (como administrador)."
    } else {
        Write-Ok 'Sin LocalDumps para python.exe'
    }
}

# --- Panel, FFmpeg y accesos directos ---------------------------------------------------------

$Frontend = Join-Path $Root 'frontend'
$PanelIndex = Join-Path $Frontend 'dist\index.html'
$DesktopDir = [Environment]::GetFolderPath('Desktop')
if ($env:PERCHAS_DESKTOP_DIR) { $DesktopDir = $env:PERCHAS_DESKTOP_DIR }
# "Pausar Perchas" ya no se crea en el Escritorio (2026-11-28, decision del dueño): se abria por
# error y dejaba la automatizacion en pausa. Se pausa con el boton del panel; el script de
# emergencia sigue en scripts\Pausar-Perchas.ps1 por si el panel no responde.
$ShortcutNames = @('Perchas Colombia AI')
$RetiredShortcutNames = @('Pausar Perchas')
$FirewallScript = Join-Path $PSScriptRoot 'Configurar-Firewall-FFmpeg.ps1'

# Vite 7 exige Node 20.19+ o 22.12+. Devuelve $null si no hay Node o la version no sirve.
function Test-NodeVersion {
    $node = Get-Command node -ErrorAction SilentlyContinue
    if (-not $node) { return $null }
    $raw = (& $node.Source --version) 2>&1
    if ("$raw" -notmatch '^v(\d+)\.(\d+)\.(\d+)') { return $null }
    $v = [version]"$($Matches[1]).$($Matches[2]).$($Matches[3])"
    $ok = ($v -ge [version]'22.12.0') -or (($v -ge [version]'20.19.0') -and ($v.Major -eq 20))
    if ($ok) { return "$v" } else { return $null }
}

# P-03: busca ffmpeg.exe y ffprobe.exe en PERCHAS_FFMPEG_DIR, el PATH y los paquetes de WinGet.
function Find-FfmpegTools {
    $dirs = New-Object System.Collections.Generic.List[string]
    if ($env:PERCHAS_FFMPEG_DIR) { $dirs.Add($env:PERCHAS_FFMPEG_DIR) }
    foreach ($name in 'ffmpeg', 'ffprobe') {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) { $dirs.Add((Split-Path -Parent $cmd.Source)) }
    }
    $pkgs = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages'
    if (Test-Path -LiteralPath $pkgs) {
        $hit = Get-ChildItem -LiteralPath $pkgs -Filter 'ffmpeg.exe' -Recurse -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($hit) { $dirs.Add($hit.DirectoryName) }
    }
    foreach ($d in $dirs) {
        if ((Test-Path -LiteralPath (Join-Path $d 'ffmpeg.exe')) -and
            (Test-Path -LiteralPath (Join-Path $d 'ffprobe.exe'))) { return $d }
    }
    return $null
}

function Test-Shortcuts {
    foreach ($n in $ShortcutNames) {
        if (-not (Test-Path -LiteralPath (Join-Path $DesktopDir "$n.lnk"))) { return $false }
    }
    return $true
}

function New-PerchasShortcut {
    param([string]$Name, [string]$Script)
    New-Item -ItemType Directory -Force -Path $DesktopDir | Out-Null
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut((Join-Path $DesktopDir "$Name.lnk"))
    $lnk.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$Script`""
    $lnk.WorkingDirectory = $Root
    $lnk.Description = $Name
    $lnk.Save()
}

if ($Comprobar) {
    Write-Host '== Perchas Colombia AI: comprobacion (no cambia nada) ==' -ForegroundColor Cyan
    $missing = 0
    if (Test-Path -LiteralPath $Python312) { Write-Ok 'Python 3.12' } else { $missing++; Write-Host "  [FALTA] Python 3.12 en $Python312" -ForegroundColor Red }
    if (Test-Path -LiteralPath $VenvPy) { Write-Ok 'Entorno virtual' } else { $missing++; Write-Host '  [FALTA] Entorno virtual (backend\.venv)' -ForegroundColor Red }
    $nv = Test-NodeVersion
    if ($nv) { Write-Ok "Node $nv" } else { $missing++; Write-Host '  [FALTA] Node 20.19+ o 22.12+ (winget install OpenJS.NodeJS.LTS)' -ForegroundColor Red }
    $ff = Find-FfmpegTools
    if ($ff) { Write-Ok "FFmpeg y FFprobe en $ff" } else { $missing++; Write-Host '  [FALTA] FFmpeg/FFprobe (winget install Gyan.FFmpeg, o defina PERCHAS_FFMPEG_DIR)' -ForegroundColor Red }
    if ($ff -and (Test-Path -LiteralPath $VenvPy)) {
        Push-Location $Backend
        try { $prevEap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'; & $VenvPy -W ignore::RuntimeWarning -m app.media.toolpin --comprobar *> $null; $pinCode = $LASTEXITCODE; $ErrorActionPreference = $prevEap } finally { Pop-Location }
        if ($pinCode -eq 0) { Write-Ok 'Huella de FFmpeg registrada y correcta' } else { $missing++; Write-Host '  [FALTA] Huella de FFmpeg sin registrar o distinta: ejecute install.ps1' -ForegroundColor Red }
        & (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -NoProfile -ExecutionPolicy Bypass -File $FirewallScript -Comprobar *> $null
        if ($LASTEXITCODE -eq 0) { Write-Ok 'Firewall de FFmpeg configurado' } else { $missing++; Write-Host '  [FALTA] Firewall de FFmpeg sin configurar: ejecute como administrador scripts\Configurar-Firewall-FFmpeg.ps1' -ForegroundColor Red }
    }
    if (Test-Path -LiteralPath $PanelIndex) { Write-Ok 'Panel compilado (frontend\dist)' } else { $missing++; Write-Host '  [FALTA] Panel sin compilar: ejecute install.ps1' -ForegroundColor Red }
    if (Test-Shortcuts) { Write-Ok "Accesos directos en $DesktopDir" } else { $missing++; Write-Host "  [FALTA] Accesos directos en $DesktopDir" -ForegroundColor Red }
    if ($missing -eq 0) { Write-Host 'Todo listo.' -ForegroundColor Green; exit 0 }
    Write-Host "Faltan $missing elemento(s)." -ForegroundColor Yellow
    exit 1
}

# --- Instalacion ---------------------------------------------------------------------------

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

# 3. Dependencias: versiones fijadas CON HASHES (si un hash no coincide, la instalacion falla)
#    y solo ruedas (wheels): nunca se ejecuta codigo de instalacion de un sdist.
$req = if ($Dev) { 'requirements-dev.txt' } else { 'requirements.txt' }
Write-Host "Instalando dependencias ($req, --require-hashes)..."
Invoke-Checked $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '--quiet',
    '--require-hashes', '--only-binary=:all:', '-r', (Join-Path $Backend $req))

# 4. Carpeta de datos con ACL solo para el usuario actual y SYSTEM (T-16, F1-12).
Write-Host "Protegiendo la carpeta de datos ($DataDir)..."
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$icacls = Join-Path $env:SystemRoot 'System32\icacls.exe'
& $icacls $DataDir '/inheritance:r' '/grant:r' "*$($sid):(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -eq 0) {
    Write-Ok 'ACL: solo el usuario actual y SYSTEM'
    & $icacls $DataDir
} else {
    Add-Warn 'No se pudo fijar la ACL de la carpeta de datos. Ejecuta: icacls para revisarla.'
}

# 5. Regla de firewall que bloquea la entrada al puerto (T-09). Requiere administrador.
Write-Host 'Comprobando la regla de firewall...'
$rule = Get-NetFirewallRule -DisplayName $FirewallRuleName -ErrorAction SilentlyContinue
if ($rule) {
    Write-Ok "Regla de firewall presente: $FirewallRuleName"
} elseif (Test-IsAdmin) {
    New-NetFirewallRule -DisplayName $FirewallRuleName -Direction Inbound -Action Block `
        -Protocol TCP -LocalPort $Port -Profile Any `
        -RemoteAddress '0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255' | Out-Null
    Write-Ok "Regla de firewall creada: $FirewallRuleName"
} else {
    Add-Warn "No hay regla de firewall '$FirewallRuleName' y no eres administrador. Ejecuta install.ps1 como administrador una vez, o: New-NetFirewallRule -DisplayName '$FirewallRuleName' -Direction Inbound -Action Block -Protocol TCP -LocalPort $Port -Profile Any -RemoteAddress '0.0.0.0-126.255.255.255','128.0.0.0-255.255.255.255'"
}

# 6. Comprobacion del equipo (C-10, T-15).
Write-Host 'Comprobando el equipo...'
Test-BitLocker
Test-WindowsPassword
Test-LocalDumps

# 7. Hook pre-commit (escaner de secretos + ruff + mypy) para el repositorio.
$git = Get-Command git -ErrorAction SilentlyContinue
if ($git -and (Test-Path -LiteralPath (Join-Path $Root '.git'))) {
    & $git.Source -C $Root config core.hooksPath scripts/hooks
    if ($LASTEXITCODE -eq 0) { Write-Ok 'Hook pre-commit activado (core.hooksPath = scripts/hooks)' }
    else { Add-Warn 'No se pudo activar el hook pre-commit: git config core.hooksPath scripts/hooks' }
} else {
    Add-Warn 'git no esta disponible o esto no es un repositorio: no se activo el hook pre-commit.'
}

# 8. Migraciones de la base de datos (crea %LOCALAPPDATA%\PerchasColombiaAI si hace falta).
Write-Host 'Aplicando migraciones...'
Push-Location $Backend
try {
    Invoke-Checked $VenvPy @('-m', 'alembic', 'upgrade', 'head')
} finally {
    Pop-Location
}

# 9. Panel: npm ci + npm run build (el backend sirve frontend\dist en "/").
if ($SinPanel) {
    Add-Warn 'Se omitio la compilacion del panel (-SinPanel).'
} else {
    $nodeVersion = Test-NodeVersion
    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if (-not $nodeVersion -or -not $npm) {
        Add-Warn 'No se encontro Node 20.19+/22.12+ con npm: no se pudo compilar el panel. Instale Node (winget install OpenJS.NodeJS.LTS) y vuelva a ejecutar install.ps1.'
    } else {
        Write-Host "Compilando el panel (Node $nodeVersion)..."
        Push-Location $Frontend
        try {
            Invoke-Checked $npm.Source @('ci', '--no-audit', '--no-fund')
            Invoke-Checked $npm.Source @('run', 'build')
        } finally {
            Pop-Location
        }
        if (Test-Path -LiteralPath $PanelIndex) { Write-Ok 'Panel compilado en frontend\dist' }
        else { Add-Warn 'La compilacion termino pero falta frontend\dist\index.html.' }
    }
}

# 10. FFmpeg y FFprobe (P-03): sin ellos no se adaptan videos ni imagenes.
$ffmpegDir = Find-FfmpegTools
if ($ffmpegDir) {
    Write-Ok "FFmpeg y FFprobe encontrados en $ffmpegDir"
    # P-02: registrar la huella SHA-256 (el backend solo ejecuta el FFmpeg registrado).
    Push-Location $Backend
    try {
        $prevEap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        & $VenvPy -W ignore::RuntimeWarning -m app.media.toolpin --registrar --dir-ffmpeg $ffmpegDir
        $pinCode = $LASTEXITCODE; $ErrorActionPreference = $prevEap
        if ($pinCode -eq 0) { Write-Ok 'Huella de FFmpeg registrada' }
        else { Add-Warn 'No se pudo registrar la huella de FFmpeg: sin ella no se adaptaran videos ni imagenes.' }
    } finally {
        Pop-Location
    }
    # P-02: bloquear la red de ffmpeg/ffprobe en el firewall (requiere administrador).
    if (Test-IsAdmin) {
        & (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -NoProfile -ExecutionPolicy Bypass -File $FirewallScript
        if ($LASTEXITCODE -eq 0) { Write-Ok 'Firewall de FFmpeg configurado' }
        else { Add-Warn 'No se pudo configurar el firewall de FFmpeg: ejecute como administrador scripts\Configurar-Firewall-FFmpeg.ps1' }
    } else {
        Add-Warn 'Firewall de FFmpeg sin configurar: ejecute como administrador scripts\Configurar-Firewall-FFmpeg.ps1'
    }
    if (-not $env:PERCHAS_FFMPEG_DIR -and -not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
        Add-Warn "FFmpeg no esta en el PATH (solo en $ffmpegDir). Defina la variable de usuario PERCHAS_FFMPEG_DIR con esa carpeta para que la app lo encuentre."
    }
} else {
    Add-Warn 'Falta FFmpeg/FFprobe. Instale con: winget install Gyan.FFmpeg (o defina PERCHAS_FFMPEG_DIR con la carpeta que tenga ffmpeg.exe y ffprobe.exe).'
}

# 11. Accesos directos en el Escritorio (se recrean: idempotente).
New-PerchasShortcut -Name 'Perchas Colombia AI' -Script (Join-Path $PSScriptRoot 'Iniciar-Perchas.ps1')
foreach ($old in $RetiredShortcutNames) {
    $oldLnk = Join-Path $DesktopDir "$old.lnk"
    if (Test-Path -LiteralPath $oldLnk) { Remove-Item -LiteralPath $oldLnk -Force }
}
Write-Ok "Accesos directos en $DesktopDir"

if ($script:Warnings.Count -gt 0) {
    Write-Host ''
    Write-Host "Instalacion completada con $($script:Warnings.Count) aviso(s) de seguridad (revisalos arriba)." -ForegroundColor Yellow
} else {
    Write-Host 'Instalacion completada sin avisos.' -ForegroundColor Green
}
Write-Host 'Inicia con el acceso directo "Perchas Colombia AI" del Escritorio (o .\scripts\Iniciar-Perchas.ps1)' -ForegroundColor Green

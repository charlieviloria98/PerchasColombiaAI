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
#>
[CmdletBinding()]
param(
    [switch]$Dev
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

if ($script:Warnings.Count -gt 0) {
    Write-Host ''
    Write-Host "Instalacion completada con $($script:Warnings.Count) aviso(s) de seguridad (revisalos arriba)." -ForegroundColor Yellow
} else {
    Write-Host 'Instalacion completada sin avisos.' -ForegroundColor Green
}
Write-Host 'Inicia con: .\scripts\Iniciar-Perchas.ps1' -ForegroundColor Green

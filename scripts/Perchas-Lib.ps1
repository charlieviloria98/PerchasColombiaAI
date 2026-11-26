# Funciones compartidas del lanzador (se cargan con ". .\Perchas-Lib.ps1"). Compatible con PowerShell 5.1.

# Decide si un proceso es el backend de Perchas (M-03, T-04). Funcion pura (sin consultar el
# sistema) para poder probarla. El venv de Windows lanza el python.exe real como proceso hijo:
# el hijo conserva la linea de comandos "-m app.main", y su PADRE es el python.exe del venv.
function Test-BackendProcessIdentity {
    param(
        [string]$ExecutablePath,
        [string]$CommandLine,
        [string]$ParentExecutablePath,
        [Parameter(Mandatory)][string]$VenvPython
    )
    if (-not $CommandLine -or $CommandLine -notmatch '(^|\s)-m\s+app\.main(\s|$)') { return $false }
    $venv = [System.IO.Path]::GetFullPath($VenvPython)
    foreach ($candidate in @($ExecutablePath, $ParentExecutablePath)) {
        if ($candidate -and ([string]::Equals([System.IO.Path]::GetFullPath($candidate), $venv,
                [System.StringComparison]::OrdinalIgnoreCase))) { return $true }
    }
    return $false
}

# True si el proceso $OwnerPid (dueno del puerto) es el backend de Perchas de ESTE proyecto.
function Test-PortOwnerIsOurBackend {
    param([int]$OwnerPid, [Parameter(Mandatory)][string]$VenvPython)
    if (-not $OwnerPid) { return $false }
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$OwnerPid" -ErrorAction SilentlyContinue
    if (-not $p) { return $false }
    $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ParentProcessId)" -ErrorAction SilentlyContinue
    $parentExe = $null
    if ($parent) { $parentExe = $parent.ExecutablePath }
    return (Test-BackendProcessIdentity -ExecutablePath $p.ExecutablePath -CommandLine $p.CommandLine `
        -ParentExecutablePath $parentExe -VenvPython $VenvPython)
}

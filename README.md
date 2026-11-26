# Perchas Colombia AI

Sistema local de automatización de contenido para redes sociales. Corre solo en tu PC
(`127.0.0.1`), sin exponer puertos a Internet.

Estado: **Fase 1 - Cimientos seguros** (backend esqueleto, sin integraciones externas).

## Requisitos
- Windows 10, Python 3.12 en `C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\python.exe`
- PowerShell 5.1

## Instalación e inicio
```powershell
.\scripts\install.ps1          # crea el venv, instala dependencias y migra la BD
.\scripts\Iniciar-Perchas.ps1  # arranca el backend y abre http://127.0.0.1:8765
```

## Desarrollo
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest
ruff check .
mypy app
```

Los datos (BD, logs, temporales, respaldos) viven en `%LOCALAPPDATA%\PerchasColombiaAI\`,
nunca dentro del repositorio. Los secretos se guardan solo en el Administrador de credenciales
de Windows.

Documentación: `docs/modelo-datos.md`. Contrato de construcción y arquitectura en la bóveda de Obsidian.

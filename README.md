# Perchas Colombia AI

Sistema local de automatización de contenido para redes sociales. Corre solo en tu PC
(`127.0.0.1`), sin exponer puertos a Internet.

Estado: **Fase 1 - Cimientos seguros** (backend con sesión por token de arranque, configuración
por capas y controles F1-xx; sin integraciones externas).

## Requisitos
- Windows 10, Python 3.12 en `C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\python.exe`
- PowerShell 5.1
- Recomendado (el instalador lo comprueba y avisa): cuenta de Windows con contraseña o PIN,
  BitLocker activo y Microsoft Edge.

## Instalación e inicio
```powershell
.\scripts\install.ps1 -Dev     # venv, dependencias (con hashes), ACL de datos, firewall, hook pre-commit
.\scripts\Iniciar-Perchas.ps1  # arranca el backend y abre el panel en una ventana de Edge
```

### Cómo arranca (token de arranque invisible)
No hay usuario ni contraseña, pero tampoco se puede usar la API sin autenticarse:

1. El backend genera un **token de arranque** (256 bits, de un solo uso, caduca a los 120 s) y
   lo deja en `%LOCALAPPDATA%\PerchasColombiaAI\run\bootstrap.token` (permisos solo del usuario).
2. El lanzador verifica que el puerto es de su proceso, lee y borra el archivo y abre
   `http://127.0.0.1:8765/bootstrap?t=<token>`.
3. El backend lo canjea una sola vez por una cookie de sesión (`HttpOnly; SameSite=Strict`) y
   redirige al panel. Sin esa cookie toda la API responde 401 ("abre Perchas desde el acceso
   directo").

### Perfil de navegador dedicado
El panel se abre con `msedge.exe --app=... --user-data-dir=%LOCALAPPDATA%\PerchasColombiaAI\navegador`:
un perfil propio, sin extensiones (para que agentes como Claude in Chrome no puedan operar el
panel). Si Edge no está instalado se usa el navegador predeterminado y se avisa.

Detalle de todos los controles: `docs/seguridad-fase1.md`.

## Desarrollo
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest
ruff check .
ruff format --check .
mypy app
```

Antes de cada commit se ejecuta el hook `scripts/hooks/pre-commit` (escáner de secretos,
ruff y mypy). Dependencias: editar `backend/requirements*.in` y ejecutar
`.\scripts\actualizar-dependencias.ps1` (versiones con 14 días o más, con hashes, `pip-audit`).

Los datos (BD, logs, temporales, respaldos) viven en `%LOCALAPPDATA%\PerchasColombiaAI\`,
nunca dentro del repositorio. Los secretos se guardan solo en el Administrador de credenciales
de Windows (la app no arranca con ningún otro almacén de secretos).

Documentación: `docs/modelo-datos.md`, `docs/seguridad-fase1.md`. Contrato de construcción y
arquitectura en la bóveda de Obsidian.

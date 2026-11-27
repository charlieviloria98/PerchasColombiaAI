# Perchas Colombia AI

Sistema local de automatización de contenido para redes sociales. Corre solo en tu PC
(`127.0.0.1`), sin exponer puertos a Internet.

Estado: **listo para la entrega y el piloto en Facebook**. Backend FastAPI con sesión por token de
arranque, motor de automatización con aprobación del dueño por publicación, IA (Claude), integración
con Google (Drive, Calendar) y Composio (Facebook, Instagram), WhatsApp y TikTok asistidos, analítica,
respaldos cifrados y panel React que el propio backend sirve en `http://127.0.0.1:8765/`. Todo se
entrega en **modo simulador**; el modo real se activa **por red** con `scripts\Activar-ModoReal.ps1`.

## Inicio rápido
Documentación de entrega para el dueño (lenguaje sencillo, en `docs/entrega/`):

1. `docs/entrega/Manual de usuario.md`: qué hace la app, instalación desde cero, cómo abrirla y cerrarla,
   recorrido por las pantallas y el día a día (aprobar publicaciones, pausar en una emergencia).
2. `docs/entrega/Puesta en marcha.md`: lista ordenada de lo que hay que hacer antes de usarla de verdad
   (clave y tope de Claude, Google, documento maestro, Composio, BitLocker, política de privacidad,
   piloto en Facebook).
3. `docs/entrega/Guia de mantenimiento.md`: dónde están los datos y los registros, actualizar, verificar
   (`scripts\verificar.ps1`), respaldos y qué hacer ante cada falla.
4. `docs/entrega/Limitaciones y pendientes.md`: lo que la app no hace y lo que queda abierto.

Resumen de tres comandos (PowerShell, dentro de la carpeta del proyecto):
```powershell
.\scripts\install.ps1          # una sola vez: instala, compila el panel, comprueba FFmpeg y crea los accesos del Escritorio
.\scripts\Iniciar-Perchas.ps1  # abrir la app (no cierre esa ventana: ahí aparece el código de confirmación)
.\scripts\Pausar-Perchas.ps1   # pausa de emergencia (con -Reanudar se levanta)
```
`install.ps1 -Comprobar` revisa Node, FFmpeg, el panel y los accesos directos sin cambiar nada.
Modo real por red (solo el dueño, con la app cerrada): `.\scripts\Activar-ModoReal.ps1 -Red facebook`
y `.\scripts\Desactivar-ModoReal.ps1 -Red facebook`.
La app se entrega en modo SIMULADOR (no publica nada real hasta que el dueño autorice el modo real).

## Requisitos
- Windows 10, Python 3.12 en `C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\python.exe`
- PowerShell 5.1
- Node 20.19+ o 22.12+ (compila el panel) y FFmpeg/FFprobe (`winget install Gyan.FFmpeg`, o
  `PERCHAS_FFMPEG_DIR`)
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
   redirige al panel (`frontend\dist`, o la carpeta de `PERCHAS_PANEL_DIR`). Sin esa cookie toda la API responde 401 ("abre Perchas desde el acceso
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

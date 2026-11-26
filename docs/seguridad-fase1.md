# Seguridad de la Fase 1 (cimientos)

Resumen operativo de los controles F1-xx del modelo de amenazas. Las pruebas viven en
`backend/tests/security/` (el ID del control está en el nombre de cada prueba).

## Cómo arranca la app (ADR-016, T-03, T-04, T-05)

```
Iniciar-Perchas.ps1
  1. lanza el backend:  python -m app.main  (solo 127.0.0.1:<puerto>, socket exclusivo)
  2. el backend genera un TOKEN DE ARRANQUE (256 bits, un solo uso, caduca a los 120 s)
     y lo escribe en  %LOCALAPPDATA%\PerchasColombiaAI\run\bootstrap.token
     (ACL: solo el usuario actual; se restringe ANTES de escribir el token; nunca va a logs)
  3. el lanzador comprueba que el puerto pertenece al proceso que acaba de iniciar,
     lee el token y BORRA el archivo
  4. abre  http://127.0.0.1:<puerto>/bootstrap?t=<token>
  5. el backend canjea el token UNA vez por la cookie  perchas_session
     (HttpOnly; SameSite=Strict; Path=/; sin Secure porque es http en loopback)
     y redirige (303) a /
```

Por qué un archivo y no stdout/stdin: con stdout el lanzador tendría que redirigir la salida
del proceso (y mezclaría el secreto con registros); con stdin, `Start-Process` de PowerShell 5.1
no permite una tubería. El archivo con ACL propia es simple y verificable. Aceptado: el token
aparece un instante en la línea de comandos de Edge (un solo uso, 120 s, mismo usuario).

Toda la API (y `/`) exige la cookie válida; sin ella: `401` con
`{"error":{"code":"sesion_requerida","message":"Sesión no válida. Abre Perchas desde el acceso directo..."}}`.
Excepciones: `GET /bootstrap` y `GET /api/health`, que sin sesión solo devuelve `{"status":"ok"}`
(con sesión incluye versión, hora y estado de la BD).

- Cinco canjes fallidos queman el token (hay que reiniciar para obtener otro).
- Sesiones en memoria: caducan a las 8 h de inactividad o 24 h absolutas, y al reiniciar el backend.
- El token CSRF (`GET /api/csrf`) está ligado a la sesión: `HMAC-SHA256(clave del proceso, id de sesión)`.
- Si Perchas ya está en ejecución y la sesión del navegador caducó, hay que cerrar Perchas
  (Ctrl+C en su ventana) y volver a iniciarlo (reemisión de token sin reinicio: pendiente).

## Perfil de navegador dedicado (C-02, T-05)

El lanzador abre el panel con:

```
msedge.exe --app=<url> --user-data-dir=%LOCALAPPDATA%\PerchasColombiaAI\navegador
           --no-first-run --no-default-browser-check --disable-extensions
```

Es un perfil propio y vacío, sin extensiones (Claude in Chrome no está ahí). Para verificarlo:
abre `edge://extensions` en esa ventana (debe estar vacío). Si Edge no está instalado, el
lanzador usa el navegador predeterminado y AVISA de que esa protección no aplica; en ese caso
bloquea `127.0.0.1` y `localhost` en las extensiones de IA del navegador.

## Defensas HTTP (middleware `app/core/security.py`)

| Control | Comportamiento |
|---|---|
| F1-02 Host | Solo `127.0.0.1:<puerto>` o `localhost:<puerto>` (uno solo); si no, **421** |
| F1-04 Sesión | Cookie obligatoria (ver arriba) |
| F1-03 CSRF | Métodos que cambian estado: `Origin` exacto, `Sec-Fetch-Site: same-origin` si viene, `X-CSRF-Token` de la sesión y `Content-Type: application/json` cuando hay cuerpo (415). Multipart solo en la lista blanca `multipart_allowlist` (vacía por ahora) |
| Cuerpo | Máximo 1 MB (413, por `Content-Length` y contando bytes si no hay); 15 s para recibirlo completo (408) |
| F1-05 Cabeceras | CSP, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, COOP/CORP `same-origin`, `Cache-Control: no-store` en `/api/*` y `/bootstrap`; sin CORS |
| F1-09 Logs | Redacción en el handler raíz (patrones + valores literales de secretos cargados), log de acceso propio SIN query string, loggers de terceros en WARNING, `debug=False` |

uvicorn: `access_log=False`, sin proxy headers, `timeout_keep_alive=5`, `limit_concurrency=64`,
cabeceras de hasta 16 KB, cierre ordenado a los 10 s.

## Sistema y configuración

- **F1-01** el host no es configurable; si el entorno define `PERCHAS_HOST`, `HOST` o
  `UVICORN_HOST` con otra IP, el proceso termina con error.
- **F1-06** el socket usa `SO_EXCLUSIVEADDRUSE` (aborta si el puerto está ocupado).
- **F1-07** si el backend de keyring no es `WinVaultKeyring`, la app no arranca. La BD solo guarda `secret_refs`.
- **F1-08** un `.env` o variable `PERCHAS_*` con nombre de secreto (`*_TOKEN`, `*_SECRET`, `*_KEY`, `*PASSWORD*`...) o con valor con formato de token impide arrancar (el mensaje lista nombres, nunca valores).
- **F1-11** la auditoría se encadena con HMAC-SHA256 (`k_audit` en el keyring, se crea en el primer arranque); la cadena se verifica al arrancar: si está rota se registra un CRITICAL y `app.state.automation_paused = True` (la automatización de la Fase 2 debe respetar esa bandera). Los cambios de configuración registran `actor=panel`, sesión (derivada, no la cookie) y el diff.
- **F1-12** `install.ps1` fija la ACL de la carpeta de datos (solo el usuario y SYSTEM), crea la regla de firewall (si es administrador) y comprueba BitLocker, contraseña de Windows y LocalDumps (avisa, no bloquea). El backend verifica la ACL al arrancar y se niega si `Users`, `Everyone` o `Authenticated Users` tienen acceso.
- **F1-13** `requirements*.txt` con `==` y `--hash` (generados con `scripts/actualizar-dependencias.ps1`); `install.ps1` instala con `--require-hashes --only-binary=:all:`; `pip-audit --strict` sin hallazgos. Hook pre-commit (abajo).
- **F1-14** `app/core/http.py` es el único cliente HTTP: HTTPS, lista blanca de hosts, TLS verificado, IP privadas/loopback/link-local bloqueadas tras resolver el DNS (también al conectar), redirecciones revalidadas.

## Configuración por capas (`settings`)

`GET /api/settings` y `PUT /api/settings/{clave}` con cuerpo `{"valor": ...}`. Claves y defaults:

| Clave | Default |
|---|---|
| `modo_real` | `false` (simulador). Activarlo devuelve 428 hasta la Fase 7 (código de confirmación) |
| `limites` | `max_contenidos_dia=4`, `max_por_red_dia=3`, `max_atrasados_al_arrancar=1` (no pueden superar esos valores) |
| `horarios` | `horas=["08:30","17:30"]`, `zona_horaria="America/Bogota"` |
| `ia` | `proveedor=claude`, `modelo=claude-opus-5-5`, `effort_copy=low`, `effort_analisis=medium`, `tope_mensual_usd=10` |
| `presupuesto_publicidad_semanal_cop` | `0` |

Un valor corrupto en la BD vuelve al default (nunca relaja un límite). Sin secretos.

## Hook pre-commit

`install.ps1` ejecuta `git config core.hooksPath scripts/hooks`. El hook `scripts/hooks/pre-commit`:

1. `scripts/hooks/secret_scan.py --staged`: escáner de secretos en Python puro (mismos patrones
   que el redactor del logger + formatos extra + entropía + archivos prohibidos como `.env`,
   `*.pem`, `*.db`). Lee el contenido del índice. Los valores falsos de pruebas se aceptan en
   `scripts/hooks/secret_scan_baseline.json` (solo huellas); en pruebas usa el prefijo `FAKE-`.
2. `ruff check` y `ruff format --check`.
3. `mypy app` (strict).

Falla cerrado: sin `backend\.venv` no se commitea.

## Mantenimiento de dependencias

Editar `backend/requirements.in` / `requirements-dev.in`, ejecutar
`scripts\actualizar-dependencias.ps1` (solo versiones con 14 días o más) y revisar el diff.
Nota: `anthropic` 2.x usa `httpx2`; cuando se implemente el `TextProvider` (Fase 5) hay que
pasarle un cliente HTTP que respete la política de `app/core/http.py`.

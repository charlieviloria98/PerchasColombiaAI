# Evidencias de la Fase 1 y correcciones de la auditoria

Fecha: 2026-11-26. Responde a `Auditoria Fase 1.md` (H-01, M-01..M-05, B-01..B-09). Decisiones:
ADR-018 (entrega del token), ADR-019 (herramientas de F1-13), ADR-020 (F1-04 desde otra cuenta).

Equipo: Windows 10 Pro, Python 3.12.10, venv `backend\.venv`. Las pruebas manuales usaron un
directorio de datos temporal (`PERCHAS_DATA_DIR`) y puertos altos (48765-48768); no tocaron
`%LOCALAPPDATA%\PerchasColombiaAI`.

## Pruebas manuales (H-01)

### F1-01. El servidor real solo escucha en 127.0.0.1

Comando: backend real (`python -m app.main`, venv del proyecto) con `PERCHAS_PORT=48765`.

```
> netstat -ano | findstr ":48765"
  TCP    127.0.0.1:48765        0.0.0.0:0              LISTENING       17624

> Get-NetTCPConnection -LocalPort 48765 -State Listen
LocalAddress LocalPort  State OwningProcess
127.0.0.1        48765 Listen         17624
```

Resultado: una sola entrada, en `127.0.0.1`; ninguna en `0.0.0.0` ni `[::]`. Cumple.

### F1-06. Port squatting

(a) `python -m http.server 48766 --bind 127.0.0.1` ya en marcha; se arranca el backend en ese puerto:

```
Perchas no puede arrancar: el puerto 48766 de 127.0.0.1 ya esta en uso por otro programa (o hay
otra copia de Perchas abierta). Cierrala e intentalo de nuevo.
codigo de salida del backend: 1
```

(b) Mismo escenario con el lanzador (`scripts\Iniciar-Perchas.ps1`, `PERCHAS_PORT=48766`):
`El backend se detuvo al arrancar`, codigo de salida 1, no se abre ninguna ventana.

(c) M-03: un programa ajeno que responde 200 en `/api/health` ocupa el puerto y Perchas esta detenido:

```
Otro programa esta usando el puerto 48766 (PID 26232) y no es Perchas. No se abre el panel por seguridad.
Cierra ese programa (o cambia PERCHAS_PORT) e intentalo de nuevo.
codigo de salida del lanzador: 1
procesos msedge antes=0 despues=0
```

(d) `Test-PortOwnerIsOurBackend` con el backend real en el puerto: `True` (el proceso hijo
`Python312\python.exe -m app.main` tiene como padre el `python.exe` del venv). Con un
`http.server` lanzado desde el mismo venv: `False` (la linea de comandos no es `-m app.main`).

Cumple.

### F1-12. ACL del directorio de datos y del archivo del token

```
> icacls %TEMP%\perchas-evid-datos
NT AUTHORITY\SYSTEM:(I)(OI)(CI)(F)
BUILTIN\Administradores:(I)(OI)(CI)(F)
DESKTOP-QA4OPK0\ADMIN:(I)(OI)(CI)(F)

> icacls %TEMP%\perchas-evid-datos\run\bootstrap.token
DESKTOP-QA4OPK0\ADMIN:(F)
```

El archivo del token queda solo para el usuario actual, sin herencia (`/inheritance:r`). El
directorio de datos temporal solo tiene SYSTEM, Administradores y el usuario (sin Users ni
Everyone); el backend verifica esto al arrancar (`check_directory_acl`) y avisa de cuentas ajenas
(B-09). La carpeta real de datos se endurece con `scripts\install.ps1` (`icacls /inheritance:r`).
Cumple.

### F1-04 "desde otra cuenta de Windows" (ADR-020)

No se crea una cuenta de usuario en el PC del dueno. Se sustituye por pruebas automaticas sobre la
ACL real (en `backend\tests\security\test_auditoria_fase1.py`):

- `test_F1_04_acl_real_del_archivo_del_token_solo_usuario_actual`: crea el archivo con
  `FileBootstrapSink`, lee su DACL con `icacls /save` y comprueba que esta protegida (`D:P`) y que
  el unico principal con acceso es el SID del usuario actual.
- `test_F1_04_cookie_de_sesion_http_only_strict`: la cookie es `HttpOnly; SameSite=Strict`.
- `test_B09_acl_real_de_otra_cuenta_se_detecta_como_desconocida`: otorga acceso real a otra cuenta
  y comprueba que se detecta.

La prueba con otra cuenta real queda como opcional en el checklist de entrega.

## Herramientas de F1-13 (ADR-019)

- `bandit==1.9.4` y `pip-audit==2.10.1` en `backend\requirements-dev.in/.txt`, con hashes, resueltos
  con `--uploaded-prior-to 2026-11-12` (publicados hace mas de 14 dias).
- `scripts\verificar.ps1` ejecuta en orden: escaner propio, gitleaks (historial y arbol, con
  `.gitleaks.toml`), ruff check, ruff format --check, mypy strict, bandit, pip-audit (produccion y
  desarrollo) y pytest. Termina con codigo distinto de 0 si algo falla y no se detiene en el primer
  error.
- El hook `scripts\hooks\pre-commit` llama tambien a `gitleaks git --staged`; si gitleaks no esta
  instalado avisa y falla (cerrado).
- Bandit: `[tool.bandit] skips = ["B101", "B404", "B603"]` en `backend\pyproject.toml`. Justificacion:
  B404/B603 son los `subprocess` de `core/acl.py` (rutas absolutas de System32, lista de argumentos,
  sin shell), ya revisados por ruff (S404/S603) con `noqa` justificado por linea; B101 son `assert`
  que solo estrechan tipos para mypy. Todo lo demas sigue activo.
- Semgrep se omite (ADR-019): sin soporte nativo oficial en Windows.

Salida de `pip-audit --strict` (requirements.txt y requirements-dev.txt): `No known vulnerabilities found`.

## Hallazgos no corregidos o corregidos parcialmente

| Hallazgo | Decision | Justificacion |
|---|---|---|
| M-05 (`job_events` sin HMAC; IP y user-agent) | Corregido: la cadena HMAC de `job_events` y su verificacion al arrancar ya estaban en el commit de la Fase 2 (`app/automation/events.py`, `test_M05_*` en `tests/automation`); aqui se anade `ip` y `user_agent` al evento `settings.update` | Pendiente fuera de este alcance: `append_job_event` lee el ultimo hash sin `BEGIN IMMEDIATE` (misma clase de carrera que M-02) y vive en `app/automation`; debe usar el mismo patron que `AuditService._begin_exclusive`. |
| M-04 (token en `?t=` y en la linea de comandos de Edge) | Aceptado segun ADR-018 | Mitigado: uso unico, 120 s, redirect 303 a `/`, `no-store`, `no-referrer`, perfil dedicado y, ahora, las peticiones cross-site no pueden quemarlo (B-01). Riesgo residual: un proceso del mismo usuario que lea `Win32_Process.CommandLine` antes del canje (ya tiene el mismo nivel que el dueno). |
| B-06 (cookie no aislada por puerto) | No corregido | Es una propiedad de las cookies. Mitigado por `SameSite=Strict` y el perfil dedicado de Edge. Documentado como riesgo residual. |
| I-01 (SDK de Anthropic con su propio cliente HTTP) | Pendiente de la Fase 5 | Ya hay un transporte con la politica de `SafeHttpClient` en `app/ai/transport.py` (otro trabajo). |
| I-02 (ruta de Python fija, venv de herramientas sin hashes) | No corregido | Solo afecta a `install.ps1`/`actualizar-dependencias.ps1`; riesgo bajo y fuera de este alcance. |
| I-03 (truncacion del final de la cadena) | No corregido | Requiere un ancla externa (keyring o archivo con ACL); se evalua junto con M-05. |
| Pruebas Pester de `Test-OwnedByUs` | Sustituido | Se prueba `Test-BackendProcessIdentity` desde pytest invocando PowerShell (ver `test_M03_*`), sin depender de Pester. |

Nota sobre B-01: segun ADR-018 no cuentan los fallos cross-site. Se rechaza sin tocar el token toda
peticion con `Sec-Fetch-Site` distinto de `none` y `same-origin` (el lanzador abre la URL como
navegacion directa, que envia `none`). Sin la cabecera (clientes que no son navegador) los fallos
cuentan como antes.

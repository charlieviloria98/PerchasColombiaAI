# Despliegue en servidor (Etapa 3)

> Decisión: ADR-028. El programa ya está preparado. **Publicarlo lo hace el dueño con sus cuentas**
> (hosting, dominio y Google Cloud): Claude no crea cuentas ni maneja credenciales.

## 1. Por qué no solo Vercel

Vercel sirve muy bien para páginas (el panel), pero el motor de Perchas necesita:

- estar **siempre encendido** (el reloj que publica, la lectura de Fuentes y la analítica);
- **disco** para la base SQLite, los respaldos y los videos que adapta FFmpeg;
- tareas que tardan minutos.

Las funciones de Vercel se apagan tras cada petición y no guardan disco. Por eso:

- **Recomendado:** todo (panel y motor) en **un solo contenedor** con disco persistente, en
  Railway, Render o Fly.io. Es lo más simple y lo más seguro (un solo origen).
- **Opcional:** el panel en Vercel y el motor en el contenedor (sección 7).

## 2. Qué cambia en modo servidor

| | En el equipo (modo `local`) | En el servidor (modo `servidor`) |
|---|---|---|
| Dirección | `http://127.0.0.1:8765` | `https://su-dominio` (HTTPS del hosting) |
| Secretos | Administrador de credenciales de Windows | `secretos.bin` cifrado con la **clave maestra** |
| Clientes | `…\clientes\<n.º>` y `PerchasColombiaAI.cliente-<n.º>` | `/data/clientes/<n.º>/` con su propio `secretos.bin` (subclave propia) |
| Acceso de emergencia | `Iniciar-Perchas.ps1 -Emergencia` | token en `/data/run/bootstrap.token` (consola del hosting; vale 2 minutos desde el arranque) |
| Código de confirmación | Ventana del lanzador | **Registros (logs)** del hosting |
| FFmpeg | Job Object de Windows con límite de memoria | Límite de memoria del contenedor |

Lo demás es igual: login con Google, roles, multicliente, aprobación de cada publicación y
modo real por red.

## 3. Variables del contenedor

| Variable | Obligatoria | Valor |
|---|---|---|
| `PERCHAS_URL_PUBLICA` | Sí | `https://panel.su-dominio.co` (HTTPS, sin ruta) |
| `PERCHAS_CLAVE_MAESTRA` | Sí, **como secreto** | La genera `python -m app.tools.clave_maestra` (ver abajo) |
| `PERCHAS_HOSTS_EXTRA` | Según el hosting | Otros Host aceptados, separados por comas (p. ej. el del chequeo de salud: en Railway `healthcheck.railway.app`) |
| `PORT` | La pone el hosting | Puerto interno (por defecto 8080) |
| `PERCHAS_CLAVE_MAESTRA_FILE` | Alternativa | Ruta de la clave montada como archivo secreto (p. ej. `/run/secrets/clave`). Es mejor que la variable cuando el hosting lo permite: no queda en el entorno del proceso. El archivo debe poder leerlo el usuario uid 10001, y si también define `PERCHAS_CLAVE_MAESTRA`, la variable tiene prioridad |
| `PERCHAS_PROXY_IPS` | Recomendada | IP o rango del proxy del hosting en el que se confía para `X-Forwarded-*`. Por defecto `*` (cualquiera): vale solo si al contenedor **únicamente** llega el proxy. Afecta a la IP que queda en la auditoría; las cookies son siempre Secure en el servidor |

La imagen ya trae `PERCHAS_MODO=servidor` y `PERCHAS_DATA_DIR=/data`.

**La clave maestra:**

- Se genera en el equipo con `cd backend` y `.venv\Scripts\python -m app.tools.clave_maestra`.
- Se pega **solo** como variable secreta del hosting, nunca en un archivo ni en un `.env`. Si
  aparece en un `.env`, Perchas no arranca.
- **Guárdela también en un lugar seguro** (un gestor de contraseñas). Si se pierde, los secretos
  del servidor no se pueden recuperar y hay que volver a pegarlos en Conexiones.

## 4. Pasos (Railway como ejemplo; Render y Fly son equivalentes)

1. Cree un proyecto nuevo desde el repositorio de GitHub. Railway detecta el `Dockerfile` de la raíz.
2. **Disco persistente:** agregue un *Volume* montado en `/data`. Sin él, se pierde todo en cada
   despliegue.
3. **Una sola réplica.** Las sesiones viven en memoria y la base es SQLite: no escale a 2 o más
   instancias.
4. Variables: las de la sección 3. Ponga `PERCHAS_CLAVE_MAESTRA` como secreta.
5. Dominio: asigne el dominio (el del hosting o uno propio) y use esa dirección exacta en
   `PERCHAS_URL_PUBLICA`.
6. Chequeo de salud: ruta `/api/health`. Si el hosting manda otro Host, agréguelo a
   `PERCHAS_HOSTS_EXTRA`.
7. Despliegue. En los registros debe verse «Perchas en modo servidor».

## 5. Primer ingreso y Google

1. **Cliente OAuth de Google (lo crea el dueño en Google Cloud):** tipo **Aplicación web**, con
   estos URI de redirección autorizados:
   - `https://su-dominio/api/auth/google/callback` (iniciar sesión)
   - `https://su-dominio/api/oauth/google/callback` (conectar Drive)

   El cliente «Escritorio» que usa el equipo no sirve para el servidor.
2. **Acceso de emergencia:** el token **solo vale 2 minutos desde que arranca** el contenedor
   y sirve una sola vez. Reinicie el servicio, abra enseguida la consola del contenedor (en
   Railway, *Shell* o `railway ssh`), ejecute `cat /data/run/bootstrap.token` y abra
   `https://su-dominio/bootstrap?t=<token>`. Si vence, reinicie y repita.
3. En **Conexiones**, pegue el ID y el secreto del cliente OAuth web.
4. Cree el administrador desde la consola del contenedor:
   `cd /app/backend && python -m app.tools.usuarios crear-admin --correo su-correo@gmail.com`
   (en la consola del hosting la clave ya está en el entorno; **no la pegue a mano en la shell**:
   quedaría en el historial).
5. Cierre la pestaña de emergencia y entre con «Continuar con Google».
6. Vuelva a conectar en Conexiones Google Drive, Composio y la clave de Claude: **los secretos del
   equipo no viajan al servidor**.

## 6. Antes de encenderlo: evitar publicaciones dobles

Si Perchas sigue encendido en el equipo **y** en el servidor con las mismas cuentas, se publicaría
dos veces. Antes de activar el modo real en el servidor:

- ejecute `Pausar-Perchas.ps1` en el equipo y cierre Perchas allí;
- o desactive en el equipo el modo real de cada red (`Desactivar-ModoReal.ps1`).

**Pasar los datos del equipo al servidor** (publicaciones, historial): haga un respaldo en el
panel del equipo y restáurelo en el servidor **con la misma versión** del programa. Los secretos
no van en el respaldo: se pegan de nuevo (paso 5.6).

## 7. Opcional: panel en Vercel

> **Advertencia:** con esta opción el motor también queda accesible directamente en su propia
> dirección (sin pasar por Vercel). Solo úsela si el hosting permite restringir el acceso al motor
> (por IP de Vercel o por red privada). La opción recomendada sigue siendo un solo contenedor.

Solo si quiere el panel en Vercel; el motor sigue en el contenedor. Cree `frontend/vercel.json`
con la dirección del contenedor (no se incluye en el repositorio para no publicar una dirección
inventada):

```json
{
  "rewrites": [
    { "source": "/api/:path*", "destination": "https://motor.su-dominio/api/:path*" },
    { "source": "/login", "destination": "https://motor.su-dominio/login" },
    { "source": "/bootstrap", "destination": "https://motor.su-dominio/bootstrap" },
    { "source": "/(.*)", "destination": "/index.html" }
  ]
}
```

En el contenedor: `PERCHAS_URL_PUBLICA=https://<dominio de Vercel>` y
`PERCHAS_HOSTS_EXTRA=motor.su-dominio`. En Google, los URI de redirección usan el dominio de Vercel.

## 8. Límites conocidos

- El contenedor escucha solo por IPv4 (0.0.0.0). Railway y Render conectan por IPv4; en Fly.io use el proxy público (no la red privada solo IPv6).
- La imagen no se ha probado en vivo en ningún hosting: haga un despliegue de prueba antes de usarla en serio.
- Una sola instancia (sesiones en memoria; al redesplegar hay que volver a entrar).
- FFmpeg no tiene el límite de memoria propio de Windows: lo pone el contenedor. Asigne al menos
  1 GB de memoria.
- Los códigos de confirmación aparecen en los registros del hosting: quien pueda leer esos
  registros puede confirmar acciones. Limite el acceso a la cuenta del hosting.
- Google: con cuentas ajenas al dueño, el permiso de Drive exige verificar la app (ver
  `Limitaciones y pendientes.md`).

## 9. Requisitos legales antes de desplegar

En el servidor, los correos y nombres de los usuarios, las publicaciones, los respaldos y las
claves cifradas quedan en el disco del proveedor, probablemente fuera de Colombia. Antes de dar
acceso a otras personas en el servidor (borrador, no es asesoría legal):

1. **Política pública actualizada:** publicar en la página legal una nueva versión de la política
   que incluya las secciones 4B, 4C y 4D de `docs/legal/politica-de-privacidad.md`, con el nombre
   y el país del proveedor elegido (y de Vercel, si se usa).
2. **Revisión del abogado:** transferencia internacional de datos (Ley 1581, art. 26, y guías de
   la SIC; verificar vigencia), condiciones de tratamiento de datos del proveedor (y de Vercel) y
   contrato con cada negocio cliente.
3. **Condiciones del proveedor:** leer y guardar sus términos y su acuerdo de tratamiento de datos,
   anotar el país de los servidores y cuánto tiempo guarda los registros.
4. **Cuenta del hosting:** solo el dueño, con verificación en dos pasos (los registros muestran los
   códigos de confirmación).
5. **Google:** en la pantalla de consentimiento de Google Cloud, el enlace a la política debe ser
   la URL pública ya actualizada, y el dominio del servidor debe coincidir con el declarado.
6. **Al dejar el servidor:** borrar el volumen `/data` y la variable `PERCHAS_CLAVE_MAESTRA` en el
   proveedor.

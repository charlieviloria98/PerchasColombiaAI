# Despliegue Vercel + Railway (panel en Vercel, motor siempre encendido en Railway)

> Esta guía es para el dueño. **Usted crea las cuentas y pega las claves**: Claude no crea cuentas
> ni maneja credenciales. Complementa a `Despliegue en servidor.md` (secciones 1, 3, 4 y 7).

## 1. Cómo queda armado

```
Navegador  ->  Vercel (panel React, dominio *.vercel.app)
                  |  reenvía /api, /login, /auth, /bootstrap
                  v
               Railway (motor + base de datos + FFmpeg, siempre encendido, disco /data)
```

- **Vercel** muestra el panel y funciona como puerta: el navegador solo ve la dirección de Vercel.
- **Railway** corre el motor 24 horas (reloj que publica, lectura de Fuentes, FFmpeg, base SQLite).
- Vercel **no** puede correr el motor: sus funciones se apagan después de cada petición.

Archivos de este paso (ya están en el proyecto):

| Archivo | Para qué |
|---|---|
| `railway.json` | Le dice a Railway que use el `Dockerfile`, revise `/api/health` y reinicie si falla |
| `frontend/vercel.json` | Le dice a Vercel cómo compilar el panel, a dónde reenviar `/api`, `/login`, `/auth` y `/bootstrap`, y que añada a cada reenvío la cabecera secreta `x-origin-secret` (leída de la variable `PERCHAS_ORIGIN_SECRET` de Vercel; el valor **no** está en el archivo) |
| `scripts/configurar-vercel.mjs` | Pone la dirección real de Railway dentro de `frontend/vercel.json` y comprueba que ninguna regla hacia el motor se quedó sin la cabecera secreta |

## 2. Antes de empezar

- Cuenta de **Railway** (la crea usted, con verificación en dos pasos) y plan con volumen de disco.
- Cuenta de **Vercel** (ya conectada: equipo «AD»).
- Cuenta de **Google Cloud** con una pantalla de consentimiento.
- En su equipo: Node 22 y el CLI de Vercel (`npm i -g vercel`, luego `vercel login`).
- Una persona con Python en el proyecto, solo para generar la clave maestra.

## 3. Paso a paso (el orden importa)

### Paso 1. Crear el motor en Railway

1. En Railway: **New Project** -> **Deploy from GitHub repo** y elija este repositorio
   (o suba la carpeta con el CLI de Railway). Railway lee `railway.json` y el `Dockerfile` de la raíz.
2. **Una sola réplica.** No suba el número de instancias (las sesiones viven en memoria y la base es SQLite).
3. **Disco:** en el servicio, **Settings -> Volumes -> Add Volume**, punto de montaje `/data`.
   Sin esto se pierde todo en cada despliegue.
4. **Memoria:** deje al menos 1 GB (FFmpeg).
5. Genere la **clave maestra** en su equipo:
   ```
   cd backend
   .venv\Scripts\python -m app.tools.clave_maestra
   ```
   Cópiela y **guárdela en un gestor de contraseñas**. Si se pierde, los secretos del servidor no se recuperan.
5b. Genere el **secreto de origen** (la «llave» que solo Vercel y Railway conocen; impide que alguien
   hable con el motor saltándose Vercel):
   ```
   python3 -c "import secrets;print(secrets.token_urlsafe(48))"
   ```
   Guárdelo también en el gestor de contraseñas. **No lo pegue en ningún archivo** (ni `.env`, ni
   `vercel.json`, ni notas del repositorio). Mínimo 32 caracteres; el comando da 64.
6. En el servicio: **Variables**. Cree estas (la clave maestra como variable normal de Railway, nunca en un archivo `.env`):

   | Variable | Valor por ahora |
   |---|---|
   | `PERCHAS_URL_PUBLICA` | provisional: `https://REEMPLAZAR.vercel.app` (se corrige en el paso 5) |
   | `PERCHAS_CLAVE_MAESTRA` | la clave del punto 5 (marque como secreta) |
   | `PERCHAS_HOSTS_EXTRA` | `healthcheck.railway.app` (el paso 3 agrega el dominio de Railway) |
   | `PERCHAS_ADMIN_CORREO` | `redxoria@gmail.com` |
   | `PERCHAS_ORIGIN_SECRET` | el secreto del punto 5b (marque como **secreta**). Con ella, el motor responde 403 a toda petición que no venga de Vercel, salvo `/api/health` |
   | `PERCHAS_REQUIERE_ORIGEN_VERCEL` | `true` (si falta `PERCHAS_ORIGIN_SECRET`, el motor se niega a arrancar en vez de quedar abierto) |
   | `PORT` | no la escriba: Railway la pone sola (por defecto 8080) |

7. **Settings -> Networking -> Generate Domain.** Railway le da algo como `https://xxxx.up.railway.app`.
8. Despliegue. En **Deploy Logs** debe verse «Perchas en modo servidor».
   - El motor puede quedar marcado «fallando» el chequeo de salud hasta el paso 5 porque la URL pública es provisional. Es normal; el chequeo de Railway entra con el Host `healthcheck.railway.app`, que ya está permitido.

### Paso 2. Copiar la dirección de Railway

Copie la dirección completa, por ejemplo `https://xxxx.up.railway.app` (sin barra al final, sin ruta).
Agregue **solo el dominio** a `PERCHAS_HOSTS_EXTRA`, separado por coma:
`healthcheck.railway.app,xxxx.up.railway.app`.

### Paso 3. Apuntar el panel al motor

En la carpeta del proyecto:

```
node scripts/configurar-vercel.mjs https://xxxx.up.railway.app
```

El script exige `https`, rechaza rutas y claves dentro de la dirección, y deja `frontend/vercel.json`
listo. Se puede repetir si cambia la dirección. Al final le recuerda el valor de `PERCHAS_HOSTS_EXTRA`.

### Paso 4. Publicar el panel en Vercel

```
cd frontend
vercel link          # primera vez: elija el equipo «AD» y cree el proyecto
vercel deploy --prod
```

Antes del primer `vercel deploy --prod`, cree la variable del secreto de origen en Vercel:
**Settings -> Environment Variables -> Add**, nombre `PERCHAS_ORIGIN_SECRET`, el **mismo valor** que en
Railway, tipo **Sensitive**, entorno **Production**. Vercel la lee en cada petición y la pone en la
cabecera `x-origin-secret` (documentado en *vercel.json -> routes -> transforms -> env*). Si cambia el valor,
cámbielo en los dos sitios y vuelva a desplegar.
Solo exporte el secreto en su terminal si quiere que `configurar-vercel.mjs` compruebe que no quedó
escrito en `vercel.json` (`PERCHAS_ORIGIN_SECRET=... node scripts/configurar-vercel.mjs <URL>`); no hace falta.

Vercel compila con `npm ci` y `npm run build` y entrega una dirección como `https://perchas-xxxx.vercel.app`.
Si quiere un dominio propio, agréguelo en Vercel (Settings -> Domains) y úselo desde aquí en adelante.
Para que el sitio sea privado (enlace + contraseña) siga la sección **«Hacer el sitio privado»** después del paso 6.

### Paso 5. Corregir la dirección pública en Railway

En Railway cambie `PERCHAS_URL_PUBLICA` por la dirección **de Vercel** (la que usará la gente, con `https`,
sin ruta), por ejemplo `https://perchas-xxxx.vercel.app`. Railway reinicia el servicio solo.
Desde ahora el motor acepta solo ese origen para iniciar sesión y confirmar acciones.

### Paso 6. Google

1. Google Cloud -> **APIs y servicios -> Credenciales -> Crear credenciales -> ID de cliente de OAuth**,
   tipo **Aplicación web** (el cliente «Escritorio» no sirve en el servidor).
2. **URI de redireccionamiento autorizados** (con el dominio de **Vercel**, no el de Railway):
   - `https://perchas-xxxx.vercel.app/api/auth/google/callback` (iniciar sesión)
   - `https://perchas-xxxx.vercel.app/api/oauth/google/callback` (conectar Drive)
3. Orígenes JavaScript autorizados: `https://perchas-xxxx.vercel.app`.
4. Primer ingreso (token de emergencia, vale **2 minutos** desde que arranca el motor):
   reinicie el servicio en Railway, abra su **Shell** y ejecute `cat /data/run/bootstrap.token`; luego abra
   `https://perchas-xxxx.vercel.app/bootstrap?t=<token>`.
5. En **Conexiones** pegue el ID y el secreto del cliente de Google.
6. Cree el administrador desde el Shell de Railway:
   `cd /app/backend && python -m app.tools.usuarios crear-admin --correo redxoria@gmail.com`
7. Cierre la pestaña de emergencia y entre con **Continuar con Google** usando `redxoria@gmail.com`.
8. Vuelva a conectar Drive, Composio y la clave de Claude (los secretos del equipo no viajan al servidor).

## 3b. Hacer el sitio privado (enlace + contraseña)

Objetivo: que solo entre quien tenga **el enlace y la contraseña**. Detrás de la contraseña sigue el
inicio de sesión con Google (solo cuentas que usted registró).

Requisitos: plan **Pro** de Vercel. *Password Protection* cuesta **20 USD al mes por proyecto** en Pro
(o va incluida si su equipo tiene el paquete antiguo «Advanced Deployment Protection»). Fuente: documentación
oficial de Vercel, *Password Protection*, consultada 2026-12-21.

1. Vercel -> su proyecto -> **Settings -> Deployment Protection -> Password Protection**.
2. Active el interruptor y elija el alcance **All Deployments**. El alcance por defecto
   («Standard Protection») **deja pública la producción** (incluida la dirección `.vercel.app` de producción).
3. Escriba una contraseña **larga** (por ejemplo, 5 o 6 palabras al azar o 20+ caracteres). Guárdela en su
   **gestor de contraseñas**; no la escriba en archivos del proyecto, en notas de Obsidian ni en chats.
4. **Save**. Vercel cobra el cargo mensual al activarla.
5. Envíe a cada persona **el enlace** (`https://perchas-xxxx.vercel.app`) y, **por otro canal**, la contraseña.
   Si alguien deja de tener acceso, cambie la contraseña (todos deberán escribirla de nuevo).
6. Ya está en el proyecto: `frontend/vercel.json` envía `X-Robots-Tag: noindex, nofollow, noarchive` en todas
   las rutas y existe `frontend/public/robots.txt`, para que los buscadores no lo indexen.

### Verificación obligatoria tras desplegar con la protección activa

Hágala en una ventana privada del navegador:

1. Abrir el enlace: debe pedir la **contraseña de Vercel**. Sin ella no se ve nada (ni `/login`).
2. Tras la contraseña, **Continuar con Google** -> elegir `redxoria@gmail.com` -> debe **volver al panel con la
   sesión iniciada**. La documentación de Vercel dice que la contraseña deja una cookie para esa dirección,
   pero **no documenta** si esa cookie viaja en la vuelta desde Google (es una navegación que viene de otro
   sitio). Por eso esta prueba es obligatoria.
3. `/api/health` y `/api/auth/me` deben responder del motor (200 y 401/200, no 403). Si responden **403
   `prohibido`**, el secreto de origen no llega: revise que `PERCHAS_ORIGIN_SECRET` exista en Vercel
   (Production) con el **mismo valor** que en Railway y vuelva a desplegar.
4. Desde su terminal, sin pasar por Vercel: `curl -i https://xxxx.up.railway.app/login` debe dar **403**
   (el motor ya no atiende peticiones directas) y `curl -i https://xxxx.up.railway.app/api/health` **200**.
5. Abrir `/bootstrap?t=<token>` (primer ingreso) y comprobar que el token llega (si responde «enlace no
   válido» con un token recién leído, el parámetro `?t=` no se reenvió: avise antes de seguir).

### Si la vuelta de Google falla con la protección activa

Síntoma: después de elegir la cuenta, Google devuelve a la pantalla de contraseña de Vercel, o el login
termina en «enlace no válido».

1. Primero, vuelva a escribir la contraseña y repita el login: si funciona la segunda vez, era solo la
   primera visita.
2. **No hay forma documentada de excluir una sola ruta** (por ejemplo `/api/auth/google/callback`) de la
   contraseña de Vercel. Las excepciones documentadas son por dominio (*Deployment Protection Exceptions*),
   la lista de `OPTIONS` y los enlaces/secretos de *bypass* (que dejarían entrar a cualquiera con el enlace).
   No use el *bypass* en la URL de Google: el secreto quedaría visible.
3. **Alternativa recomendada si falla: un solo origen en Railway** (como en `Despliegue en servidor.md`):
   `PERCHAS_URL_PUBLICA` = dirección de Railway, quite `PERCHAS_ORIGIN_SECRET` y
   `PERCHAS_REQUIERE_ORIGEN_VERCEL` (el motor deja de exigir la cabecera y lo avisa en el registro), actualice los
   URI de Google y comparta esa dirección. En ese caso la privacidad descansa en que solo entran las cuentas
   de Google que usted registró (la pantalla de login sí sería visible para quien tenga la dirección). Si
   además quiere contraseña ahí, hace falta una decisión aparte (no está implementado en el motor).

## 4. Comprobaciones rápidas

- `https://perchas-xxxx.vercel.app/api/health` debe responder (viene del motor, por Vercel).
- `https://xxxx.up.railway.app/login` (directo al motor) debe dar **403**: el secreto de origen funciona.
- `https://perchas-xxxx.vercel.app/login` muestra la pantalla de inicio de sesión del motor.
- Abrir `/calendario` directo y recargar no da error 404 (Vercel devuelve el panel).
- Iniciar sesión con Google, cerrar el navegador y volver: la sesión sigue (cookie de Vercel).
- Cualquier fallo: Railway -> Deploy Logs (motor) y Vercel -> Runtime Logs / Observability -> External Origins.

## 5. Lo que averiguamos de Vercel (documentación oficial, consultada 2026-12-21)

| Tema | Qué dice la documentación | Qué significa aquí |
|---|---|---|
| `x-forwarded-host`, `x-forwarded-proto`, `x-forwarded-for`, `x-real-ip` | Los reenvía Vercel al origen externo: dominio que pidió el visitante, protocolo y la IP pública del visitante | El motor ve `https` (cookies Secure) y la IP real en la auditoría. `PERCHAS_PROXY_IPS` por defecto es `*`, así que las usa |
| Cabecera `Host` hacia el origen | **No está documentada** para rewrites externos. En la práctica llega el dominio de Railway | Por eso `PERCHAS_HOSTS_EXTRA` debe tener el dominio de Railway. Si llegara el de Vercel, también pasa |
| `Set-Cookie` de la respuesta | **No hay una afirmación explícita** en la documentación | Se reenvía en la práctica, pero **hay que verificarlo en la prueba del paso 6** (si falla el login, es lo primero que se revisa). La cookie queda en el dominio de Vercel, lo que es lo que queremos |
| Tiempo máximo del proxy | **120 segundos** por petición proxy (todos los planes); pasado ese tiempo, error `ROUTER_EXTERNAL_TARGET_ERROR` | Aprobaciones y consultas normales pasan. Una tarea que dure más de 2 minutos en una sola petición fallaría (el motor trabaja en segundo plano, no por petición, pero un respaldo o importación muy grandes podrían acercarse) |
| Tamaño del cuerpo en rewrites externos | **No encontramos un límite documentado.** El tope de 4,5 MB que aparece en la documentación es de las *funciones* de Vercel, no de rewrites | **Sin confirmar.** Se prueba con la subida de música (hasta 30 MB) antes de confiar |
| Caché de rewrites | En proyectos nuevos Vercel respeta `Cache-Control` del origen. El motor responde `no-store` en `/api` y `/bootstrap` | No hay riesgo de que se guarde una respuesta con datos de sesión |
| Redirecciones del motor (303 a `/login`, a Google) | No documentado | Se esperan sin cambios; confirmar en la prueba |

### Subidas grandes: qué pasa y qué hacer

En el navegador solo hay **dos** subidas con archivo (lista blanca del motor): la música (`/api/musica`, tope 30 MB)
y la importación de respaldos (`/api/backups/import`). Los videos **no se suben desde el navegador**: vienen de Drive
y los procesa FFmpeg dentro de Railway, así que no pasan por Vercel.

Si al probar una subida de 20-30 MB Vercel responde 413, 502 o corta la conexión:

1. **Alternativa más simple (recomendada):** para esas dos acciones, trabaje con **un solo origen en Railway**:
   cambie `PERCHAS_URL_PUBLICA` a la dirección de Railway y use esa dirección (el contenedor ya trae el panel dentro).
   Es la configuración original de `Despliegue en servidor.md`. Actualice también los URI de Google.
2. Bajar el tamaño: comprimir la canción o dividir el respaldo.
3. No se puede subir directo a Railway desde el panel de Vercel: la cookie `SameSite=Strict` y la
   comprobación de `Origin` del motor lo rechazan a propósito.

## 6. Riesgos y pendientes

1. **Acceso directo al motor: cerrado con el secreto de origen.** Con `PERCHAS_ORIGIN_SECRET` definido, el motor
   responde 403 (sin detalles) a toda petición sin la cabecera `x-origin-secret` correcta; solo `/api/health` queda
   abierta para el chequeo de Railway. Si el secreto se filtra, genere otro y cámbielo a la vez en Railway y en
   Vercel (y vuelva a desplegar el panel). Aun así, no publique la dirección de Railway.
1b. **Token de emergencia (`/bootstrap`)**: en el servidor los intentos fallidos se cuentan **por IP**; un tercero
   agota solo sus 5 intentos y no invalida el token para usted (si fallan más de 256 IPs distintas, el token se
   quema por seguridad: reinicie el servicio para obtener otro).
2. **Cookie y redirecciones por el proxy**: sin prueba en vivo. Es el primer punto a verificar tras el despliegue.
3. **Límite de 120 s por petición** y **cuerpo máximo sin confirmar** (sección 5).
4. **Una sola instancia**: al reiniciar o redesplegar el motor, todos deben volver a iniciar sesión.
5. **Clave maestra**: guardada fuera de Railway; si se pierde hay que volver a pegar todos los secretos.
6. **Cambiar de dominio de Vercel** obliga a actualizar a la vez `PERCHAS_URL_PUBLICA` y los URI de Google.
7. **Datos fuera de Colombia** (Vercel y Railway): antes de dar acceso a otras personas, revise la sección 9 de
   `Despliegue en servidor.md` (política de privacidad y revisión del abogado; incluya a Vercel como proveedor).
8. **La imagen aún no se probó en vivo en Railway**: haga un despliegue de prueba antes de usarla en serio.
9. **Cabeceras de seguridad del panel**: `frontend/vercel.json` repite la CSP del motor (`default-src 'none'`, sin
   scripts ni estilos en línea). Si el panel agrega algo que la CSP bloquea, se verá en la consola del navegador.

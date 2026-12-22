# REDXORIA: panel en Vercel y motor en Railway

Así queda montado:

```
navegador ──► https://redxoria.vercel.app      (Vercel: panel React compilado)
                 │  rewrites externos: /api/*, /login, /auth/*, /bootstrap
                 ▼
              https://<servicio>.up.railway.app (Railway: contenedor, PERCHAS_MODO=servidor)
```

El navegador solo ve el dominio de Vercel. Por eso la cookie de sesión, el Origin y la vuelta de
Google quedan todos en el mismo origen, `https://redxoria.vercel.app`.

## 1. Variables en Railway (servicio del backend)

| Variable | Valor | Notas |
|---|---|---|
| `PERCHAS_MODO` | `servidor` | Ya viene en el `Dockerfile`. |
| `PERCHAS_URL_PUBLICA` | `https://redxoria.vercel.app` | El dominio PÚBLICO (el de Vercel), **no** el de Railway. Si luego pone un dominio propio, ponga ese. |
| `PERCHAS_HOSTS_EXTRA` | `<servicio>.up.railway.app,healthcheck.railway.app` | El Host que recibe el contenedor cuando Vercel reenvía (es el de Railway), más el del chequeo de salud de Railway. Escriba los nombres sin `https://`, separados por comas. |
| `PERCHAS_ADMIN_CORREO` | `redxoria@gmail.com` | Opcional (ese es el valor por defecto). Es el ÚNICO administrador. |
| `PERCHAS_CLAVE_MAESTRA` | *(genérela con `python -m app.tools.clave_maestra`)* | Guárdela como variable **secreta** (sealed) de Railway. |
| `PERCHAS_ORIGIN_SECRET` | *(genérelo con `python3 -c "import secrets;print(secrets.token_urlsafe(48))"`)* | Variable **secreta** de Railway, mínimo 32 caracteres, el **mismo valor** que la variable `PERCHAS_ORIGIN_SECRET` (Sensitive, Production) del proyecto de Vercel. Con ella el motor exige la cabecera `x-origin-secret` en toda petición salvo `GET/HEAD /api/health` (403 `prohibido` si falta o no coincide; comparación con `hmac.compare_digest`; la cabecera se retira antes de llegar a la app y el valor se registra en el redactor de logs). Se retira de `os.environ` al leerla. |
| `PERCHAS_REQUIERE_ORIGEN_VERCEL` | `true` | Hace obligatoria la variable anterior: sin ella el motor no arranca. Sin esta bandera, la falta del secreto solo deja un aviso en el registro (válido para un contenedor solo, sin Vercel). |
| `PERCHAS_PROXY_IPS` | *(no la defina)* | Por defecto vale `*`. En Railway solo el proxy de Railway llega al contenedor, así que eso es correcto. |

Además hace falta:

- **Volumen** montado en `/data`. Ahí van la base SQLite, `secretos.bin`, los respaldos y los
  medios. Sin volumen, todo se pierde en cada despliegue.
- **Una sola réplica** (`numReplicas: 1`, ya está en `railway.json`). Las sesiones, los flujos de
  login y el reloj que publica viven en la memoria de un solo proceso. Con 2 réplicas el login
  falla al azar y se publicaría dos veces.
- `PORT` lo pone Railway, y el `entrypoint.sh` lo copia a `PERCHAS_PORT`.

Solo se admiten esas dos variables secretas (`PERCHAS_CLAVE_MAESTRA` y `PERCHAS_ORIGIN_SECRET`), solo
en modo servidor y solo desde el entorno (nunca desde un `.env`). No ponga ningún otro secreto
(tokens, claves de API, secretos de Google): el arranque se niega a seguir (F1-08). En el equipo
local `PERCHAS_ORIGIN_SECRET` se rechaza igual que antes y el motor no hace la comprobación. Esos secretos se guardan desde el panel y quedan en
`secretos.bin` cifrado.

## 2. Google Cloud Console: qué registrar

El inicio de sesión necesita un cliente OAuth de tipo **«Aplicación web»**. El tipo «Aplicación de
escritorio» que pide la guía local **no sirve aquí**, porque solo acepta direcciones de loopback.

- **Orígenes de JavaScript autorizados:** `https://redxoria.vercel.app`
- **URI de redirección autorizados:**
  - `https://redxoria.vercel.app/api/auth/google/callback`: inicio de sesión (obligatorio).
  - `https://redxoria.vercel.app/api/oauth/google/callback`: conexión de Drive/Calendar (si se usa).
- Pantalla de consentimiento: los permisos del login son `openid email profile` (no son sensibles).
  Si la app está «En pruebas», agregue `redxoria@gmail.com` y los correos de los clientes como
  usuarios de prueba.

No registre el dominio de Railway. El backend siempre construye la vuelta con
`PERCHAS_URL_PUBLICA`, nunca con el Host que le llega.

## 3. Reglas en Vercel (`frontend/vercel.json`)

Las cuatro reglas hacia el motor van en `routes` (no en `rewrites`) porque solo `routes` admite
`transforms`. Cada una añade la cabecera secreta leyendo la variable del proyecto de Vercel en cada
petición (documentado: vercel.com/docs/project-configuration/vercel-json, «Using environment variables
in routes > In transforms», y vercel.com/docs/routing/rewrites, ejemplo `x-origin-secret`). `op: set`
sustituye cualquier valor que mande el visitante, así que no se puede falsificar desde el navegador.
**El valor del secreto no está en el archivo** (solo `$PERCHAS_ORIGIN_SECRET`), por eso
`vercel.json` se sigue versionando y no hace falta plantilla ni `.gitignore`.

```json
{
  "routes": [
    {
      "src": "^/api/(.*)$",
      "dest": "https://<servicio>.up.railway.app/api/$1",
      "headers": { "X-Robots-Tag": "noindex, nofollow, noarchive" },
      "transforms": [
        {
          "type": "request.headers",
          "op": "set",
          "target": { "key": "x-origin-secret" },
          "args": "$PERCHAS_ORIGIN_SECRET",
          "env": ["PERCHAS_ORIGIN_SECRET"]
        }
      ]
    }
    // ... igual para ^/auth/(.*)$, ^/login$ y ^/bootstrap$
  ],
  "rewrites": [
    { "source": "/((?!api/|auth/|login$|bootstrap$).*)", "destination": "/index.html" }
  ]
}
```

- `routes` y `rewrites` pueden convivir (documentado). Como el orden entre ambos no está documentado,
  la regla del panel (`index.html`) excluye las rutas del motor con una búsqueda negativa.
- `node scripts/configurar-vercel.mjs <URL_MOTOR>` cambia la URL y **falla** si alguna regla hacia el
  motor no lleva ese transform, o si el valor de `PERCHAS_ORIGIN_SECRET` exportado en la terminal
  aparece escrito en el archivo.
- Si en Vercel falta la variable, el motor recibe una cabecera vacía o incorrecta y responde 403:
  fallo seguro.
- Sin verificar en vivo: que `routes` reenvíe la query (`/bootstrap?t=...`). Se prueba en el primer
  ingreso (guía de despliegue, sección 3b).
- Hace falta **`/auth/:path*`** además de `/login`, porque la pantalla de login carga su hoja de
  estilos desde `/auth/login.css`.
- **Desactive la caché de los rewrites.** Los proyectos de Vercel creados desde abril de 2026 cachean
  los rewrites externos por defecto, según las cabeceras de origen. El backend ya responde
  `Cache-Control: no-store` en `/api/*`, en `/login` y en `/bootstrap`, y añade
  `x-vercel-enable-rewrite-caching: 0` a toda respuesta de `/api/*`, `/auth/*`, `/login` y
  `/bootstrap` (también a los 401/403/404), así que no hace falta repetirlo en `vercel.json`.
- Las fuentes del login (`/auth/fonts/*.woff2`, lista blanca fija) se sirven sin sesión con
  `Cache-Control: public, max-age=31536000, immutable`; el navegador las guarda aunque Vercel no.
  El motor guarda sus bytes en memoria al primer uso (B-2).

## 4. Qué se revisó y por qué funciona a través del rewrite

| Control | Detrás de Vercel | Resultado |
|---|---|---|
| Host (anti DNS-rebinding, 421) | Llega el Host de Railway (lo exige el enrutador de Railway). | Agréguelo a `PERCHAS_HOSTS_EXTRA`. El dominio público ya está permitido. Cualquier otro Host da 421. |
| CSRF por `Origin` | El navegador manda `Origin: https://redxoria.vercel.app`, y Vercel lo reenvía. | Solo se acepta la URL pública. Escribir directo contra el dominio de Railway da 403 (probado). |
| `Sec-Fetch-Site` | Para el navegador es `same-origin`, porque todo está en el dominio de Vercel. | Funciona igual que en local. |
| Cookie de sesión `perchas_session` | `Set-Cookie` pasa por el rewrite. No lleva `Domain`, así que queda ligada a `redxoria.vercel.app`. | `Secure; HttpOnly; SameSite=Strict; Path=/`. En modo servidor siempre `Secure`, aunque falte `X-Forwarded-Proto`. |
| Cookie del flujo `perchas_login` | `SameSite=Lax`, `Path=/api/auth/google`. Viaja en la navegación de vuelta desde Google. | Funciona. Tras la vuelta, una página intermedia del mismo origen recarga `/` para que viaje la cookie Strict. |
| `redirect_uri` de Google | Siempre `PERCHAS_URL_PUBLICA + /api/auth/google/callback`. | Nunca apunta a Railway (probado). |
| Redirecciones (`/login`, `/`) | `Location` relativo. | El navegador se queda en Vercel (probado). |
| `X-Forwarded-Proto/For` | uvicorn con `proxy_headers=True`. El proxy de Railway fija el esquema `https`. | Se envía HSTS. La IP del cliente solo se usa para registros. |
| CSP `connect-src 'self'` | El panel llama a `/api` en su mismo origen. | Funciona sin CORS (y CORS sigue desactivado). |

Si en los registros de Railway aparecen respuestas `421 host_invalido`, el Host que llega no es el
que se espera. Agregue a `PERCHAS_HOSTS_EXTRA` el valor exacto que reporte Railway.

## 5. Administrador único y arranque sin consola

- Al arrancar en modo servidor, el backend **crea** la cuenta `PERCHAS_ADMIN_CORREO` si no existe
  (o la reactiva si estaba desactivada). La operación es idempotente y queda en la auditoría como
  `usuarios.sembrar_superadmin`. La herramienta `python -m app.tools.usuarios` sigue igual.
- Solo ese correo obtiene rol de administrador, y Google debe marcarlo como verificado
  (`email_verified`). Cualquier otra cuenta `admin` que quede en la base se rechaza al entrar
  (`no_autorizado`) y no puede usar `/api/admin/*`. `POST /api/admin/administradores` responde 403
  con otro correo, o 409 con el mismo. La cuenta del superadministrador no se puede desactivar ni
  borrar.
- Si ese correo ya estaba registrado como usuario de un negocio, no se le cambia el rol. El
  registro muestra un aviso crítico y hay que borrar ese usuario cliente.

## 6. Lo que NO se resuelve solo (léalo)

1. **Primer arranque: las credenciales de Google.** El login con Google necesita que el ID y el
   secreto del cliente OAuth estén guardados en `secretos.bin`, y guardarlos exige ser
   administrador. La primera vez solo se puede entrar con el **acceso de emergencia**:
   - entre al contenedor con `railway ssh`;
   - lea `/data/run/bootstrap.token` (de un solo uso; caduca a los 120 s de arrancar; si caduca,
     reinicie el servicio);
   - abra `https://redxoria.vercel.app/bootstrap?t=<token>`.

   Desde la sesión de emergencia, guarde las credenciales en **Panel de negocios > Inicio de
   sesión con Google** (ya no están en Conexiones, que es la pantalla de cada negocio). Después ya
   no hace falta la consola. Es el único paso con consola que queda.

   **Quién puede guardarlas (decisión de seguridad).** El ID y el secreto son de TODA la
   plataforma: los guarda `POST /api/admin/google/credentials` (lo atiende siempre la instancia de
   la plataforma, aunque el superadministrador esté viendo el panel de un negocio; el antiguo
   `POST /api/oauth/google/credentials` sigue existiendo con la misma regla). Solo el
   superadministrador (`redxoria@gmail.com`, entrando con Google) puede guardarlos, cambiarlos o
   borrarlos (`/api/oauth/google/disconnect` con `borrar_credenciales`). El acceso de emergencia
   puede guardarlos **una sola vez**, mientras todavía no hay credenciales guardadas (es el
   huevo y la gallina del primer arranque: sin ellas nadie entra con Google). Si ya existen, la
   sesión de emergencia recibe 403 y hay que entrar con la cuenta de Google del superadministrador.
   Cualquier otro administrador o usuario de un negocio recibe 403.
2. **Subidas grandes.** La importación de respaldos y la subida de música pasan por el proxy de
   Vercel, que tiene límites propios de tamaño y de tiempo (no verificados para este proyecto).
   Pruébelo. Si fallan, hará falta otra vía (por ejemplo, servir panel y API desde un dominio
   propio que apunte a Railway), y eso requiere una decisión aparte.
3. **Reinicios.** Cada despliegue o reinicio de Railway cierra todas las sesiones, porque viven en
   memoria. Hay que volver a entrar con Google.
4. **El panel en `/`.** Vercel sirve `index.html` aunque no haya sesión (el backend ya no puede
   redirigir esa navegación). El panel debe mandar a `/login` cuando `/api/auth/me` responda 401.
5. **Acceso directo al dominio de Railway.** Con `PERCHAS_ORIGIN_SECRET` definido, todo da 403 salvo
   `/api/health`. Sin él (contenedor solo), las lecturas con sesión no funcionan allí porque la
   cookie es del dominio de Vercel, las escrituras dan 403 por Origin y el login falla
   (`enlace_invalido`). Conviene no publicar ese dominio en ningún caso.
6. **Token de emergencia (M-1).** En modo servidor los fallos de `/bootstrap` se cuentan por IP de
   cliente (`request.client.host`, que uvicorn toma de `X-Forwarded-For`): 5 fallos bloquean esa IP,
   no el token. Si fallan más de 256 IPs distintas se quema (fallo seguro). En el equipo local sigue
   la regla anterior (5 fallos queman el token).
7. **Sitio privado.** Vercel Password Protection (alcance *All Deployments*) se activa en el panel de
   Vercel, no en este repositorio. La vuelta de Google con la protección activa no está documentada
   por Vercel: verificarla (guía de despliegue, sección 3b).

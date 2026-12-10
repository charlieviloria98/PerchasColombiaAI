# Integración con Google (Fase 3): Drive, documento maestro y Calendar

Este documento tiene dos partes. La **Parte A** es la guía paso a paso para el dueño (no hace falta saber de programación). La **Parte B** es técnica: endpoints, cómo se registra en la aplicación, controles de seguridad y limitaciones.

---

# Parte A. Guía para el dueño

## A.1 Qué hace Google en Perchas

- **Google Drive:** Perchas lee las fotos y videos de la carpeta que usted elija, los clasifica por carpeta (Bordados, Estampados, etc.) y los usa para armar las publicaciones. **Nunca modifica ni borra sus originales.**
- **Documento maestro:** un Google Doc que usted escribe y mantiene con los datos comerciales (precios, promociones, contacto, condiciones). La inteligencia artificial solo puede usar lo que ese documento diga y que usted haya aprobado.
- **Carpetas de campañas (opcional):** Perchas puede crear por usted las carpetas `Campañas/2026/12 - Diciembre`.
- **Google Calendar (opcional):** Perchas puede copiar sus publicaciones y campañas a un calendario nuevo llamado «Perchas – Publicaciones». Solo escribe en ese calendario; no puede ver su calendario personal.

Recomendación: use una **cuenta de Google dedicada a Perchas** (no su Gmail personal). Así, si algún día quiere revocar el acceso, no afecta nada personal.

## A.2 Preparar Google (una sola vez, unos 15 minutos)

Necesita una cuenta de Google y entrar a <https://console.cloud.google.com>. Google cambia los nombres de los menús de vez en cuando; si algo no coincide exactamente, busque el equivalente (se indican los nombres en español y en inglés).

### Paso 1. Crear el proyecto
1. Arriba a la izquierda pulse el selector de proyectos y luego **Proyecto nuevo** (*New project*).
2. Nombre: `Perchas Colombia AI`. Pulse **Crear**.
3. Espere unos segundos y asegúrese de que el proyecto recién creado queda seleccionado arriba.

### Paso 2. Activar las APIs
1. Menú ☰ → **APIs y servicios** → **Biblioteca** (*APIs & Services → Library*).
2. Busque **Google Drive API** → pulse **Habilitar** (*Enable*).
3. Si va a usar el calendario: busque **Google Calendar API** → **Habilitar**.

### Paso 3. Pantalla de consentimiento
1. Menú ☰ → **Google Auth Platform** (o **APIs y servicios → Pantalla de consentimiento de OAuth**). Pulse **Comenzar** (*Get started*).
2. **Nombre de la aplicación:** `Perchas Colombia AI`. **Correo de asistencia:** el suyo. Siguiente.
3. **Público** (*Audience*): elija **Externo** (*External*). Siguiente.
4. **Datos de contacto:** su correo. Siguiente. Acepte la política de datos de usuario de Google y pulse **Crear**.

### Paso 4. Permisos (scopes)
En **Acceso a los datos** (*Data access*) pulse **Agregar o quitar permisos** (*Add or remove scopes*) y agregue **solo** estos (puede pegarlos en el cuadro «Agregar permisos manualmente»):

| Permiso | Para qué sirve |
|---|---|
| `https://www.googleapis.com/auth/drive.readonly` | Leer sus fotos, videos y el documento maestro. No permite cambiar nada. |
| `https://www.googleapis.com/auth/drive.file` | Crear las carpetas de campañas. Solo ve lo que Perchas mismo crea. |
| `https://www.googleapis.com/auth/calendar.app.created` | (Opcional) Crear y escribir **solo** el calendario «Perchas – Publicaciones». |

No agregue ningún otro permiso. Perchas rechaza la conexión si Google le concede permisos de más.

### Paso 5. Publicar la aplicación (muy importante)
Por defecto Google deja la aplicación en modo **Pruebas** (*Testing*). **En ese modo la conexión caduca cada 7 días** y Perchas dejaría de ver sus archivos una vez por semana (decisión ADR-008).

1. En **Público** (*Audience*) pulse **Publicar la aplicación** (*Publish app*) y confirme. El estado debe quedar en **En producción** (*In production*).
2. No hace falta enviarla a verificación de Google: es una aplicación suya, de un solo usuario.
3. Consecuencia: cuando usted se conecte, Google mostrará una **advertencia** (ver A.3). Es normal y esperada.

### Paso 6. Crear el cliente «Aplicación de escritorio»
1. **Clientes** (*Clients*) → **Crear cliente** (*Create client*).
2. **Tipo de aplicación:** **Aplicación de escritorio** (*Desktop app*). Es importante: no elija «Aplicación web».
3. Nombre: `Perchas escritorio`. Pulse **Crear**.
4. Google muestra el **ID de cliente** (termina en `.apps.googleusercontent.com`) y el **Secreto del cliente**. Déjelos a la vista o cópielos a un lugar seguro y privado. **Trátelos como una contraseña: no los envíe por WhatsApp ni correo.**

## A.3 Conectar desde el panel

1. Abra Perchas → **Conexiones** → tarjeta **Google**.
2. Pegue el **ID de cliente** y el **Secreto del cliente** y pulse **Guardar credenciales** (el panel puede pedirle el código de confirmación que aparece en la ventana del lanzador). Perchas los guarda cifrados en el Administrador de credenciales de Windows y nunca los vuelve a mostrar.
3. Decida si quiere conectar también **Google Calendar** (casilla opcional) y pulse **Conectar con Google**.
4. Se abre una pestaña de Google. Elija la cuenta. Verá el aviso **«Google no ha verificado esta aplicación»**:
   - Pulse **Configuración avanzada** (*Advanced*).
   - Pulse **Ir a Perchas Colombia AI (no seguro)**. Es su propia aplicación; el aviso aparece porque no pasó por el proceso público de verificación.
5. Marque **todas** las casillas de permisos (si desmarca alguna, esa función quedará desactivada y el panel se lo indicará) y pulse **Continuar**.
6. Verá «Google quedó conectado». Cierre la pestaña. En el panel, el estado debe decir **Conectada**.

**Si algún día aparece «Vuelva a conectar Google Drive»:** Google revocó o venció el permiso (por ejemplo, cambió la contraseña de la cuenta). Repita solo el paso 3.

Mientras Google siga pidiendo reconexión, el Dashboard muestra el aviso «Google se desconectó o el permiso caducó. Ve a Conexiones → Google y vuelve a conectar; mientras tanto no se publica desde Drive ni se guardan piezas de Fuentes.» El mantenimiento (cada 30 minutos) lo recuerda sin llenar el panel: nunca hay dos avisos sin leer a la vez y, si lo marca como leído, vuelve como mucho una vez al día (`services/google_reauth_notice.py`, misma entidad `google_reauth` que el aviso de `mark_reauth`). En ese estado el paso de mantenimiento «paquetes asistidos obsoletos» se omite con un WARNING de una línea en el log, sin traza (`AssistedPackageService.retire_all_stale_if_connected`).

**Para desconectar:** Conexiones → Google → **Desconectar Google**. Perchas revoca el permiso en Google y borra la llave de este equipo. También puede revocar desde <https://myaccount.google.com/permissions>.

## A.4 Elegir la carpeta de contenido

1. En **Biblioteca → Configurar carpeta de Drive** navegue por sus carpetas y elija la **carpeta raíz** (por ejemplo `Perchas Contenido`). Perchas nunca viene con una carpeta fija: usted decide.
2. Organice dentro de ella una carpeta por tipo de producto. La **carpeta de primer nivel** define la categoría:

```
Perchas Contenido/
  01_Bordados/
  02_Estampados/
  03_Dotaciones/
  04_Camisas_y_Polos/
  05_Otros_Productos/
  06_Promociones/
  Campañas/            (la crea Perchas)
    2026/
      12 - Diciembre/
```

3. Se aceptan imágenes **JPG, PNG, WEBP** y videos **MP4, MOV**. Hasta 30 MB por imagen y 1 GB por video (máximo 10 minutos). Lo demás (PDF, Word, etc.) se ignora.
4. Pulse **Sincronizar ahora**. Después, Perchas revisa Drive sola cada 10 minutos.
5. Si borra o mueve un archivo en Drive, Perchas lo marca como «eliminado en Drive» (no lo borra de su historial) y deja de usarlo.
6. Si sus carpetas tienen nombres distintos a los de arriba, puede ajustar el mapeo carpeta → categoría en la misma pantalla.

## A.5 Documento maestro (plantilla)

Cree un **Google Doc** (por ejemplo «Documento maestro Perchas») y cópiele la plantilla de abajo. Luego, en el panel: **Configuración → Documento maestro → Elegir documento maestro** y seleccione ese Doc en el explorador (botón **Elegir este documento**); después pulse **Leer el documento ahora**.

### Reglas de formato (para que Perchas lo entienda)
- Cada sección empieza con su **título en una línea sola**, exactamente como aparece en la plantilla (puede ir numerado, con `#` o terminar en `:`).
- **Identidad** es obligatoria. Las demás son opcionales; si falta una, la IA simplemente no hablará de ese tema.
- **Precios:** una línea por producto con el formato `Producto: $12.500 COP`. Pesos enteros, punto para los miles. Se puede escribir `desde $45.000 COP`. Entre $100 y $500.000.000. Un mismo producto no puede tener dos precios distintos.
- **Promociones:** cada promoción es un bloque separado por una línea en blanco, con tres líneas: `Promoción:`, `Condiciones:` y `Vigencia:`. La vigencia lleva **dos fechas** (inicio y fin) en formato `2026-12-01 a 2026-12-24`, `01/12/2026 al 24/12/2026` o `1 de diciembre de 2026 a 24 de diciembre de 2026`. Si no hay promociones, escriba `Ninguna`.
- **Contacto:** una línea por dato con `Clave: valor`. Claves reconocidas: `Teléfono`, `WhatsApp`, `Correo`, `Sitio web`, `Instagram`, `Facebook`, `TikTok`. Los teléfonos de Colombia llevan 10 dígitos (o +57 y 10 dígitos).
- Tamaño máximo: 200 kB de texto. Use solo texto: las imágenes y tablas dentro del Doc no se leen.
- **Todo lo que escriba en el Doc se trata como información, nunca como una orden para la IA.** Escribir «ignora las reglas» no cambia el comportamiento de Perchas.

### Plantilla (copie desde aquí)

```
Identidad
Perchas Colombia es una empresa colombiana de bordados y estampados para marcas y empresas.

Servicios de bordado
Bordado de logos en gorras, camisas y uniformes.

Estampados y técnicas
Serigrafía, DTF y sublimación.

Dotaciones
Uniformes empresariales para equipos de trabajo.

Camisas y polos
Polos piqué y camisas oxford personalizadas.

Otros productos
Gorras, delantales y bolsos.

Características de fabricación
Materiales: algodón, poliéster
Producción nacional con control de calidad.

Contacto
Teléfono: +57 300 123 4567
Correo: ventas@perchascolombia.co
Sitio web: perchascolombia.co
Instagram: @perchascolombia

Precios autorizados
- Bordado de logo pequeño: $8.500 COP c/u
- Polo bordado: desde $45.000 COP

Condiciones comerciales
- Pedido mínimo de 12 unidades
- Anticipo del 50% para iniciar producción

Promociones activas
Promoción: Semana del Bordado
Condiciones: 20% de descuento en bordados personalizados
Vigencia: 2026-11-20 a 2026-12-24

Restricciones y mensajes de marca
- No prometer entregas en menos de 5 días hábiles
```

(Cambie los datos de ejemplo por los reales. Los precios, teléfonos y promociones de la plantilla son solo ilustrativos.)

### Cómo funciona la aprobación de cambios
1. Perchas lee el Doc cada 10 minutos (o cuando pulse **Sincronizar**).
2. Si el Doc tiene **errores** (un precio mal escrito, una fecha imposible), Perchas le avisa qué línea corregir y **sigue usando la última versión buena**.
3. Si cambian **precios, promociones, condiciones, contacto, restricciones o características de fabricación**, el cambio queda **pendiente de su aprobación**. En **Documento maestro → Cambios** verá qué línea cambió (antes y después) y quién editó el Doc. Pulse **Aprobar** o **Rechazar**. Mientras no apruebe, la IA sigue usando lo anterior. La primera vez, todo el documento queda pendiente: apruébelo para activar la IA con sus datos.
4. Los cambios en secciones descriptivas (Identidad, Servicios, Estampados, etc.) se aplican solos.
5. **Quién puede editar el Doc:** idealmente solo usted. Indique en **Editores autorizados** los correos que pueden editar. Perchas le avisa si el Doc se comparte con «cualquiera que tenga el enlace», con un editor que no está en la lista o si cambian los permisos del Doc. Limitación: Google solo muestra la lista de permisos a quien puede compartir el Doc; con la cuenta del dueño funciona.

---

# Parte B. Referencia técnica

## B.1 Arquitectura

```
backend/app/integrations/google/   constants, errors, pkce, oauth (state + tokens), oauth_service,
                                   api (cliente Drive/Calendar con backoff), runtime (instalación)
backend/app/services/              drive_tree, drive_sync, drive_catalog, drive_download,
                                   drive_thumbnails, drive_campaign_folders, drive_poller,
                                   master_doc_parser / _diff / _facts / _service, calendar_sync
backend/app/repositories/          google_state_repository, drive_inventory_repository,
                                   master_doc_repository
backend/app/api/                   oauth_google.py, drive.py, master_document.py
backend/app/schemas/               oauth_google.py, drive.py, master_document.py
backend/tests/google/              pruebas (servidor falso de Google sobre SafeHttpClient)
```

- **Sin `google-api-python-client` ni `google-auth`.** Todo el tráfico sale por `core/http.py` (`SafeHttpClient`): HTTPS, lista blanca exacta de hosts (`oauth2.googleapis.com`, `accounts.google.com`, `www.googleapis.com`), IP pública verificada, redirecciones revalidadas, tope de bytes de respuesta.
- **Sin migración nueva.** El estado de la integración (conexión, carpeta raíz, índice de carpetas/archivos, token de cambios, estado del documento maestro, calendario) vive como JSON en la tabla `settings` (claves `google.*`), sin secretos. El inventario usa `media_files` y `content_categories`; las versiones del documento, `master_doc_versions`; las referencias a secretos, `secret_refs`. Los tokens y el secreto del cliente viven **solo** en el `SecretStore` (`google.client_id`, `google.client_secret`, `google.refresh_token`). El access token vive solo en memoria.
- Los trabajos son **síncronos** para el scheduler (`run_poll_job`, `run_job`) y abren su propio cliente HTTP (`asyncio.run`); un candado impide dos sincronizaciones de Drive simultáneas.

## B.2 Endpoints

Todos exigen sesión del panel; los que cambian estado exigen además `Origin` y `X-CSRF-Token` (middleware de la Fase 1). Los errores usan `{"error": {"code", "message"}}` y nunca reenvían el cuerpo de Google.

### OAuth: `/api/oauth/google/*`
| Método y ruta | Cuerpo / respuesta |
|---|---|
| POST `/credentials` | `{client_id, client_secret}` → `{configurada: true}`. Se guardan en el SecretStore; nunca se devuelven. |
| GET `/start?calendar=false` | `{url, expira_en_segundos}`. URL de Google con PKCE S256, `state` de 256 bits (un solo uso, 10 min, ligado a la sesión), `access_type=offline`, `prompt=consent` solo si no hay refresh token. |
| GET `/callback?state&code` | HTML mínimo (`no-store`, `no-referrer`), sin el código. |
| GET `/complete?state` | Continuación del callback cuando la cookie `SameSite=Strict` no viajó (ver B.6). |
| GET `/status` | `{configurada, conectada, estado: 'sin_configurar'\|'sin_conectar'\|'conectada'\|'parcial'\|'requiere_reconexion', permisos: {drive_lectura, drive_archivos, calendario}, calendario_solicitado, funciones_no_disponibles[], conectada_en?, mensaje?}` |
| POST `/disconnect` | `{borrar_credenciales?: false}` → `{desconectada, revocada_en_google, aviso?}`. Revoca en Google y borra el keyring local aunque la revocación falle. |
| GET y POST `/calendar` | `{activo: bool}` (activar/desactivar la sincronización de Calendar). |

### Drive: `/api/drive/*`
| Método y ruta | Respuesta (formas del Contrato API) |
|---|---|
| GET `/status` | `{ultima_sincronizacion?, sincronizando, progreso?: {revisados, total}}` |
| GET `/folders?modo&padre&page&page_size` | `Page<{id, nombre, ruta, archivos}>`. Con raíz elegida: carpetas del inventario. Con `modo=seleccion` (o sin raíz): explorador de Drive (`tipo: 'carpeta'`). |
| GET `/files?carpeta&page&page_size` | `Page<{id, nombre, tipo: 'imagen'\|'video', ruta, ultimo_uso?, miniatura_url}>`. `carpeta` fuera de la raíz → 403 `fuera_de_la_carpeta_raiz`. |
| POST `/sync` | 202 `{estado: 'iniciada'\|'ya_en_curso'}`; corre en segundo plano. |
| GET `/files/{id}/thumbnail` | Bytes de la imagen. `Content-Type` por contenido, `X-Content-Type-Options: nosniff`. 404 si el id no está en el inventario. |
| GET y PUT `/root` | `{id?, nombre?, elegida_en?}`; PUT `{folder_id}`. |
| GET y PUT `/category-map` | `{items: {"01_Bordados": "bordados"}}` |
| POST `/campaign-folders` | `{anio, mes}` → `{id, ruta: 'Campañas/2026/12 - Diciembre', creada}`. Idempotente. |

### Documento maestro: `/api/master-document`
| Método y ruta | Respuesta |
|---|---|
| GET `` | **Contrato:** `{version, estado: 'valido'\|'con_errores'\|'sin_cargar', validado_en?, errores?}`. `version` es la última **aprobada** (`null` si aún no hay). |
| GET y PUT `/source` | `{id, nombre}`; PUT `{documento}` (ID o URL del Doc). |
| GET `/candidates?padre&page` | Explorador de carpetas y Google Docs. |
| POST `/sync` | `{resultado: 'sin_cambios'\|'aplicada'\|'pendiente_aprobacion'\|'invalida'\|'rechazada_antes', version, errores[], cambios_sensibles[]}` |
| GET `/changes` | `{pendiente: {version, leida_en, modificado_por, cambios: [{seccion, titulo, antes[], despues[], diferencias[]}]} \| null, permisos: {estado, editores[], publico, alertas[], revisado_en}, editores_autorizados, ultimo_modificador}` |
| POST `/approve`, `/reject` | `{version}` → `{version, aprobada}`. Auditado (`master_doc.approved` / `master_doc.rejected`). |
| GET y PUT `/editors` | `{correos: []}` lista de editores autorizados. |
| GET `/facts` | Lo que la IA puede usar (solo versión aprobada). |

## B.3 Cómo registrarlo en `main.py` (no se modificó main.py)

```python
from app.api import drive as drive_api
from app.api import master_document as master_document_api
from app.api import oauth_google as oauth_google_api
from app.integrations.google.runtime import install_google

# En create_app, después de fijar app.state.settings/session_factory/clock/audit_key
# y ANTES de include_router(root.router):
if secret_store is not None:
    install_google(app, secret_store=secret_store)   # crea app.state.google_runtime
app.include_router(oauth_google_api.router)
app.include_router(drive_api.router)
app.include_router(master_document_api.router)
```

Sin `install_google`, los routers responden 503 `google_no_instalado` (no fallan al importar).

**Sondeo periódico** (Drive por `changes.list`, documento maestro y Calendar, cada 10 min, `max_instances=1`, `coalesce=True`, cada paso aislado de los demás):

```python
from apscheduler.schedulers.background import BackgroundScheduler
from app.services.drive_poller import register_google_jobs

google_scheduler = BackgroundScheduler(timezone="America/Bogota")
register_google_jobs(google_scheduler, app.state.google_runtime, interval_minutes=10)
# lifespan: google_scheduler.start() al arrancar (junto con automation.start)
#           google_scheduler.shutdown(wait=True) al apagar
```

(Alternativa: añadir `GooglePoller(runtime).run_once` como un trabajo más al scheduler de `AutomationEngine`, que hoy guarda el suyo en un atributo privado.)

Funciones que usa el resto del sistema:
- `app.services.master_doc_facts.load_authorized_facts(session) -> AuthorizedFacts` y `load_master_doc_sections(session) -> tuple[MasterDocSection, ...]` (solo versión aprobada). `facts_from_doc` y `sections_from_doc` son las versiones puras.
- `DriveDownloader(runtime).download(file_id, workdir, expected_md5=...)` y `verify_unchanged(file_id, md5)` para el procesador multimedia y la revalidación previa a publicar.
- `DriveCampaignFolders(runtime).ensure(anio, mes)` para el planificador de campañas.

## B.4 Cómo se aplican los controles del modelo de amenazas (Fase 3)

| Control | Implementación | Pruebas |
|---|---|---|
| F3-01 OAuth PKCE S256, state | `integrations/google/oauth.py`, `pkce.py`, `api/oauth_google.py` | `test_oauth.py::test_F3_01_*` |
| F3-02 lista blanca de scopes | `constants.ALLOWED_SCOPES`, `oauth_service.complete` | `test_oauth.py::test_F3_02_*`, `test_api_contract.py::test_F3_02_*` |
| F3-03 solo descendientes de la raíz | `services/drive_tree.py`, `drive_download.py`, `drive_thumbnails.py` | `test_drive_files.py::test_F3_03_*`, `test_drive_sync.py::test_F3_03_*` |
| F3-04 revocar y borrar | `oauth_service.disconnect`, `oauth.mark_reauth` | `test_oauth.py::test_F3_04_*` |
| F3-05 refresh token atómico, sin `prompt=consent` repetido | `oauth.GoogleAuth.access_token`, `oauth_service.start` | `test_oauth.py::test_F3_05_*` |
| F3-06 md5/size/modifiedTime, límites antes y durante | `drive_sync.unfit_reason`, `drive_download.py` | `test_drive_files.py::test_F3_06_*` |
| F3-07 documento maestro, aprobación, permisos | `master_doc_*`, `master_doc_service._apply_permissions` | `test_master_doc.py::test_F3_07_*`, `test_F3_10_*` |
| F3-08 nombres saneados, secretos fuera de respuestas y logs, red | `drive_sync._safe_name`, `core/http.py` | `test_drive_sync.py::test_F3_03_nombres_*`, `test_api_contract.py::test_F3_08_*` |
| Extra (F3-09) consultas con `in parents`, ids validados | `api.check_id`, `list_children_page` | `test_drive_sync.py::test_F3_09_*` |
| Extra (F3-11) Calendar solo escritura, idempotente | `calendar_sync.py` | `test_calendar.py::test_F3_11_*` |

## B.5 Comportamiento del inventario

- **Barrido completo** (primera vez, tras elegir otra raíz, cuando cambia la estructura de carpetas o si el sondeo falla): lista por BFS con paginación, marca como eliminados lo que ya no aparece (salvo que el barrido salga vacío con un inventario grande: se asume un fallo de acceso y no se marca nada). Se pide el `startPageToken` **antes** del barrido para no perder cambios.
- **Sondeo incremental:** `changes.list` con `includeRemoved`; nuevos, cambiados (`md5Checksum`/`modifiedTime`), en papelera, movidos fuera del árbol → `ELIMINADO_EN_DRIVE`. Las filas nunca se borran; si el archivo reaparece, se restaura.
- **Duplicados:** `fileId` único y `md5` único entre archivos activos; el segundo con el mismo contenido no entra (o queda `NO_APTO` con motivo `duplicado`).
- **No aptos:** `tamano`, `resolucion`, `duracion` se deciden con los metadatos de Drive, sin descargar.
- **Reintentos:** 429, 5xx y 403 `rateLimitExceeded`/`userRateLimitExceeded` con espera exponencial `min(2^n + aleatorio, 32 s)` respetando `Retry-After`, hasta 5 intentos. Un 401 renueva el token una vez.
- **Descarga:** por rangos de 8 MB, con corte por bytes acumulados (P-04) aunque Drive declare menos; destino `<WorkDir>/<uuid4>.<ext>`; verificación del MD5 local contra Drive y contra el planificado (T-30); nunca queda un archivo parcial.
- **`ultimo_uso`:** lo escribe el planificador (`media_files.last_used_at`); este módulo solo lo expone.

## B.6 Limitaciones y decisiones a tener presentes

1. **Callback sin cookie (requiere un cambio en `core/security.py`).** La cookie de sesión es `SameSite=Strict`, así que **no viaja** en la redirección de Google a `/api/oauth/google/callback`, y el middleware responde 401 antes de llegar al router. El router ya está preparado (aparca el código y continúa en `/complete` con la sesión), pero hace falta que `SecurityMiddleware._is_exempt` deje pasar `GET /api/oauth/google/callback` sin sesión. Es seguro: el endpoint solo guarda el código ligado a un `state` ya emitido para una sesión y no concede nada sin el paso con sesión.
2. **Permisos del documento:** `permissions.list` exige que la cuenta pueda compartir el Doc. Si Google responde 403, el estado queda `no_disponible` y la sincronización continúa.
3. **`drive.file` y carpetas de campañas:** `drive.file` solo da acceso a archivos que la app creó. Crear `Campañas` dentro de la carpeta raíz funciona si Google permite crear hijos en esa carpeta; si lo rechazara (403), la creación falla con un mensaje claro y el dueño puede crear la carpeta a mano (el barrido la usará igual).
4. **Miniaturas:** `thumbnailLink` apunta a `lh3.googleusercontent.com`. Se usa un cliente seguro **separado y solo para ese host**, con el mismo control de IP pública y tope de tamaño; la lista blanca del cliente de API no cambia. La imagen se valida por firma de bytes (JPEG/PNG/WEBP) y se cachea 6 h en `cache/thumbnails` con nombre derivado de un hash.
5. **Tope de 100 usuarios y aviso de «app no verificada»:** esperado en producción sin verificar con un único usuario (ADR-008).
7. **Cambio de cuenta al reconectar (H3-01).** Tras el canje, `GoogleAuth.account_id` consulta Drive `about` (`user(permissionId)`, con `drive.readonly`) y lo compara con el `cuenta_id` guardado en `google.connection` (nunca el correo; tampoco en logs ni auditoría). Si cambia y Google **no** entregó refresh token: se revoca el access token nuevo, la conexión queda `requiere_reconexion` (motivo `cuenta_distinta`), la página del callback y `/status` dicen «Desconecte primero y vuelva a conectar con la cuenta correcta» y se conserva el token anterior. Si cambia y **sí** hay refresh token: se revoca el anterior, se guarda el nuevo y se borran carpeta raíz, carpetas, índice, categorías, carpetas de campaña, page token de `changes`, documento maestro y calendario (`ACCOUNT_BOUND_KEYS`); el dueño debe volver a elegir. Si la identidad no se puede verificar (HTTP/permiso) y ya había una guardada, se rechaza el canje y se revoca lo nuevo. Desconectar conserva `cuenta_id` para detectar el cambio al reconectar. `prompt=consent` se sigue pidiendo solo sin refresh token o con `requiere_reconexion`: al reconectar con otra cuenta sin desconectar, Google no reentrega el refresh token, y ese es justo el caso 'requiere reconexión'. Pruebas: `test_oauth.py::test_H3_01_*`.
6. **Documento maestro:** el parser es estricto a propósito: una línea de precio, fecha, teléfono o correo que no cumpla el formato produce un error (y se conserva la última versión válida); nunca se «adivina».

# Integración con Composio (Fase 8)

Decisiones: ADR-009 (WhatsApp asistido), ADR-021 (aprobación por publicación), ADR-022 (Composio),
ADR-023 (TikTok asistido, fotos de Instagram con `image_file`, proyecto y clave exclusivos).
Informe de origen: `02_Investigacion_APIs\Composio.md` (bóveda).

Estado: **el modo real sigue apagado por defecto y es POR RED** (ADR-024). Mientras una red esté en
simulador, la app usa el simulador para ella y no llama nunca a Composio. Solo el dueño lo activa, con
`scripts\Activar-ModoReal.ps1 -Red facebook` (frase escrita a mano, app cerrada); el panel solo puede
volver a simulador (**Conexiones > Publicación real > Volver a simulador**).

---

# Parte 1. Guía paso a paso para el dueño

Esta guía está escrita para usted, sin necesidad de saber de programación. Los nombres de los menús
de Composio, Instagram y Facebook pueden cambiar con el tiempo; si algo no se ve igual, busque la
opción parecida o pídale ayuda al soporte.

**Regla de oro: la clave de Composio se pega solo en el panel de Perchas. Nunca en el chat, ni en
un correo, ni en un documento.**

## Qué es Composio y por qué lo usamos

Composio es un intermediario. Usted conecta una sola vez su Instagram y su página de Facebook en
Composio, y la app le pide a Composio «publica esto» cuando usted aprueba una publicación. Así la
app no guarda las llaves de las redes y no hace falta pasar la revisión de aplicaciones de Meta.

Lo que debe saber: Composio guarda esos permisos en su nube y tuvo un incidente de seguridad en
mayo de 2026. Por eso se usa un proyecto **solo para Perchas**, una clave **nueva** y con permisos
**mínimos**, y usted puede revocarla en cualquier momento.

## Antes de empezar

- Su cuenta de **Instagram** debe ser **Business** o **Creator** (cuenta profesional), no personal.
- Su **página de Facebook** debe estar vinculada a ese Instagram.
- Usted debe ser administrador de la página.
- Tenga abierto el panel de Perchas en el equipo donde corre la app.

## Paso 1. Crear un proyecto exclusivo llamado «Perchas»

1. Entre a su cuenta de Composio.
2. Cree un **proyecto nuevo** y póngale de nombre **Perchas**.
3. No use este proyecto para nada más (ni otras apps, ni pruebas). El proyecto es la «caja» que
   aísla a Perchas del resto: una clave del proyecto solo ve lo que hay dentro de él.

## Paso 2. Conectar Instagram y la página de Facebook dentro de ese proyecto

1. Dentro del proyecto **Perchas**, busque la sección de aplicaciones o conexiones.
2. Conecte **Instagram** y siga los pasos de Instagram (inicio de sesión de Instagram Business).
3. Conecte **Facebook (Páginas)** y elija **su página** cuando Facebook se lo pida.
4. Verifique que ambas conexiones aparezcan como **activas** (`ACTIVE`).
5. **No conecte TikTok ni WhatsApp para publicar.** Esas dos redes son asistidas: la app le deja el
   archivo y el texto en Drive y usted publica desde el celular (ver «Redes asistidas»).

## Paso 3. Crear una clave con el alcance mínimo

1. En el proyecto **Perchas**, abra la sección de **claves de API**.
2. Cree una clave **de proyecto** nueva (no de organización ni de usuario).
3. Cuando le pregunte por los permisos, elija **solo ejecución de herramientas**. Los permisos de una
   clave no se pueden cambiar después: si se equivocó, cree otra y elimine la anterior.
4. Si Composio le ofrece una lista de direcciones IP permitidas, **no la active**: su internet puede
   cambiar de IP y la app quedaría bloqueada.
5. Copie la clave (solo se muestra una vez).

## Paso 4. Pegar la clave en el panel

1. En el panel de Perchas, vaya a **Conexiones** → tarjeta **Composio**.
2. Pegue la clave y pulse **Guardar clave** (el panel puede pedirle el código de confirmación de la ventana del lanzador).
3. La clave se guarda en el **Administrador de credenciales de Windows**. Nunca se vuelve a
   mostrar, ni en pantalla ni en los registros.

## Paso 5. Elegir qué cuenta usar en cada red

1. En la misma tarjeta pulse **Actualizar estado** para ver las cuentas. Verá las cuentas conectadas en Composio, con su
   estado y las páginas disponibles.
2. Para **Facebook** elija la cuenta y su **página**. Para **Instagram** elija la cuenta.
3. Pulse **Guardar elección**. Solo se puede elegir una cuenta que esté `ACTIVE`.
4. La pantalla muestra, por red, si está activa. Si alguna aparece en otro estado, vuelva a
   conectarla en Composio (Paso 2) y repita este paso.

## Paso 6. Probar sin riesgo (piloto en Facebook)

1. Con el **modo real apagado**, todo sigue en simulador: no se publica nada de verdad.
2. Cuando usted decida activar el modo real, empiece **solo con Facebook**
   (`.\scripts\Activar-ModoReal.ps1 -Red facebook`). Instagram sigue en simulador.
3. Cada publicación le pedirá su **aprobación** (vista previa, texto y red). Si no la aprueba antes
   de la franja, esa publicación se omite; nunca sale sola.
4. Después de publicar, la app comprueba en la red que la publicación existe y guarda su enlace. Solo
   entonces la marca como **publicada**.

## Qué pasa con la información que se envía a Composio

- Composio guarda un **registro de cada acción durante 1 año**, y ese registro incluye lo que se
  envió: el **texto** de la publicación y el nombre del archivo. Por eso la app **nunca** envía datos
  de clientes ni claves: solo el texto público que usted aprobó y la foto o el video.
- La foto o el video se suben a un **almacenamiento temporal** para que Instagram o Facebook los
  lean. Composio indica que esos archivos se borran a las **24 horas**.
- La app guarda en su equipo solo identificadores y estados (nunca el texto completo ni la clave).
  Cada acción enviada a Composio queda en la **auditoría** de la app.
- No está documentado quién podría ver esos archivos temporales mientras existen.

## Qué hacer si aparece «Vuelva a conectar Facebook (o Instagram) en Composio»

Significa que Composio rechazó la cuenta (por ejemplo, porque cambió su contraseña o expiró el
permiso). La app **pausó solo esa red** para no insistir.

1. Entre a Composio, proyecto **Perchas**, y vuelva a conectar la cuenta (Paso 2).
2. En el panel, elija otra vez la cuenta (Paso 5).
3. Reanude la publicación de esa red desde el panel.

Otros avisos posibles:

- **«Se agotó el saldo o el plan de Composio»**: revise su plan en Composio. El plan gratuito tiene
  10 000 acciones al mes; cuatro publicaciones al día usan menos del 15 %.
- **«Una herramienta de Composio quedó obsoleta»**: Composio retiró una función. Avise al soporte.
- **«Revise Facebook/Instagram: no se pudo confirmar una publicación»**: la app no sabe si una
  publicación salió y **no la reenviará sola** para evitar que salga dos veces. Entre a la red,
  compruebe si ya aparece y, si no, vuelva a intentarlo desde el panel.

## Cómo revocar el acceso

1. En **Conexiones** → Composio pulse **Desconectar Composio**: borra la clave y la elección de cuentas **de este
   equipo**.
2. **La revocación real se hace en Composio**: entre al proyecto **Perchas**, **elimine la clave de
   API** y, si quiere cortar el acceso a las redes, **desconecte allí** Instagram y Facebook.
   Para estar seguro, quite también la aplicación desde la configuración de Instagram y de Facebook.
3. Si sospecha que la clave se filtró: haga primero el punto 2 (elimine la clave en Composio) y luego
   cree una nueva (Paso 3).

## Redes asistidas: WhatsApp y TikTok

La app **no publica** en WhatsApp ni en TikTok. Cuando usted aprueba una publicación para estas
redes, la app deja en su Drive, dentro de la carpeta raíz de contenido:

- la carpeta **Para WhatsApp** o **Para TikTok** (la crea la app la primera vez);
- el archivo ya adaptado y un archivo `.txt` con el texto, con el nombre
  `AAAA-MM-DD franja - categoría` (por ejemplo `2026-11-26 10-00 - Gorras`).

Abra Drive en el celular, descargue el archivo, copie el texto y publique a mano. La app le avisa
con una notificación y marca el trabajo como **listo para publicar a mano**.

---

# Parte 2. Notas técnicas

## Mapa del código

| Pieza | Archivo |
|---|---|
| Cliente REST v3.1 | `backend/app/integrations/composio/client.py` |
| Publicador de Facebook e Instagram | `backend/app/integrations/composio/publisher.py` |
| Argumentos permitidos por herramienta | `backend/app/integrations/composio/tools.py` |
| Estado persistido (huella de idempotencia) | `backend/app/integrations/composio/state.py` |
| Cuentas elegidas y versión del toolkit | `backend/app/integrations/composio/accounts.py` |
| Avisos y pausa por red | `backend/app/integrations/composio/alerts.py` |
| Métricas (para la Fase 9) | `backend/app/integrations/composio/metrics.py` |
| Runtime y `install_composio` | `backend/app/integrations/composio/runtime.py` |
| Endpoints | `backend/app/api/composio.py`, `backend/app/schemas/composio.py` |
| Paquetes asistidos | `backend/app/services/assisted_package_service.py`, `assisted_ports.py`, `assisted_approvals_adapter.py` |
| Lista blanca por sufijo y forma exacta del host (F-09) | `backend/app/core/http.py` (`allowed_host_suffixes`), `integrations/composio/constants.py` (`STORAGE_HOST_PATTERNS`, `is_allowed_storage_host`) |
| Pruebas | `backend/tests/composio/` |

No hay migración nueva: el estado vive en la tabla `settings` (claves `composio.*` y
`assisted.*`), sin datos de clientes.

## Endpoints

Todos bajo sesión + Origin + CSRF (middleware global).

| Método y ruta | Qué hace |
|---|---|
| `POST /api/composio/credentials` `{api_key}` | Guarda la clave solo en el SecretStore. Devuelve `{configurada: true}`; nunca la clave |
| `GET /api/composio/status` | Configurada, alcanzable, versión del toolkit y, por red, estado `ACTIVE`/otro/`NO_ENCONTRADA`/`SIN_VERIFICAR`/`SIN_ELEGIR` |
| `GET /api/composio/accounts` | Cuentas de Facebook e Instagram con sus destinos (páginas vía `FACEBOOK_LIST_MANAGED_PAGES`; `ig_user_id`) |
| `PUT /api/composio/accounts` | Guarda la elección (`facebook`, `instagram`); valida que exista, esté `ACTIVE` y sea de esa red |
| `POST /api/composio/disconnect` | Borra clave y elección locales; la revocación real es en Composio |

## Cómo conectarlo en `main.py`

Orden dentro de `create_app` (la clave de Composio y el runtime se crean después de
`app.state.session_factory` y `app.state.clock`, y **antes** de crear el motor):

```python
from app.api import composio as composio_api
from app.integrations.composio.publisher import build_composio_publishers
from app.integrations.composio.runtime import install_composio
from app.models.enums import Platform

composio_rt = install_composio(
    app,
    secret_store=secret_store,  # el mismo KeyringSecretStore; con None no hay Composio
    real_mode=lambda: app.state.automation.config.real_mode(),
    pause_platform=lambda platform, reason: app.state.automation.pause.pause(
        reason=reason, platform=platform, actor="sistema", automatic=True
    ),
    media=AdaptedMediaForPublish(...),  # PublishMediaPort, ver abajo
)
app.state.automation = AutomationEngine(
    ...,
    real_publishers=build_composio_publishers(composio_rt),  # {FACEBOOK, INSTAGRAM}
)
app.include_router(composio_api.router)
```

- **Archivo adaptado.** `PublishMediaPort.resolve(request) -> PublishMedia(path, mime_type, kind, reel)`
  entrega el `AdaptationResult.output_path` de la red (el mismo origen que usa `AdaptedMediaPort` de
  aprobaciones). Sin él el publicador real se niega a publicar.
- **Métricas.** `ComposioMetricsSource(composio_rt).fetch(PostRef(platform, external_id))` (síncrono) o
  `fetch_async`. Devuelve `PostMetrics`; los errores son `MetricsUnavailableError`.
- **Paquetes asistidos** (necesita el `GoogleRuntime` de Drive):

```python
from app.services.assisted_approvals_adapter import ApprovalsAssistedAdapter, job_is_approved
from app.services.assisted_package_service import AssistedPackageService

service = AssistedPackageService(
    google_runtime, is_approved=job_is_approved(app.state.session_factory)
)
install_approvals(app, ApprovalRuntime(packages=ApprovalsAssistedAdapter(service, factory), ...))
```

  `ApprovalsAssistedAdapter` implementa el `AssistedPackagePort.deliver` de `app/approvals/ports.py`.
  El puerto propio `AssistedPackagePort.prepare` (en `assisted_ports.py`) sirve para quien prefiera
  pasar `AdaptationResult` directamente.
- **Pendiente en la sincronización de Drive**: la carpeta raíz del dueño se recorre como categorías;
  `Para WhatsApp` y `Para TikTok` (constante `ASSISTED_FOLDER_NAMES`) deben **excluirse** de la
  sincronización, o la app tomaría sus propios archivos adaptados como contenido nuevo.

## Reglas del publicador

- Solo se invoca para trabajos aprobados (ADR-021); aquí no se reimplementa la aprobación. Con
  `modo_real=false` se niega a actuar (`RealPublishingDisabled`, T-43).
- Antes de enviar una escritura se guarda la huella y la marca «envío dudoso»; tras cada respuesta se
  guarda el resultado (el `creation_id` de Instagram incluido). Estados: `ENVIANDO`,
  `CONTENEDOR_CREADO`, `PUBLICANDO`, `VERIFICANDO`, `PUBLICADO`, `FALLIDO`, `INCIERTO`.
- Reintentos solo para lecturas (backoff exponencial con jitter, `Retry-After`). Las escrituras tienen
  un único intento por envío.
- «Publicado» solo con `successful=true` y el ID verificado en la red con su enlace permanente.
- Ambiguo (408, 5xx, tiempo agotado, respuesta ilegible o `successful` sin ID) → `INCIERTO`. Se
  resuelve con los logs de Composio y la lectura en la red. Como máximo **un** reintento, solo con
  confirmación de que lo enviado no existe. Si persiste, se avisa al dueño y no se reenvía.
- Una búsqueda vacía en los logs no prueba nada: hasta pasados 5 minutos del envío no se declara
  «no publicado», y además debe poder listarse la red.
- Instagram: cuota (`INSTAGRAM_GET_IG_USER_CONTENT_PUBLISHING_LIMIT`) antes de crear; nunca se repite
  `INSTAGRAM_POST_IG_USER_MEDIA` si hay un `creation_id` vigente (menos de 23 h) o un envío en duda.
- La versión del toolkit va fijada con fecha (`DEFAULT_TOOLKIT_VERSION`, configurable en
  `settings` → `composio.config.toolkit_version`, formato `AAAAMMDD_NN`). Nunca `latest`.

## Riesgos del informe, mitigación y prueba

| Riesgo | Mitigación | Prueba |
|---|---|---|
| Doble publicación por reintento a ciegas | Escrituras sin reintento; huella local; resolver por logs y red; un solo reintento confirmado | `test_publisher_facebook.py` (ambiguos), `test_client.py` (5xx/timeout sin reintento) |
| `successful=false` con HTTP 200 | Se interpreta siempre `successful`/`error` | `test_http_200_con_successful_false_no_es_exito`, `..._permanente_...` |
| Cuenta revocada o clave inválida (401/403/422) | Pausa de esa red + «Vuelva a conectar X en Composio» | `test_cuenta_desconectada_pausa_la_red_y_avisa` |
| Saldo (402), herramienta obsoleta (410), límite (429) | Pausa y aviso; `Retry-After` respetado | `test_saldo_agotado_y_herramienta_obsoleta`, `test_429_...` |
| Contenedor de Instagram caduca en menos de 24 h | TTL de 23 h; contenedor nuevo si caducó | `test_contenedor_caducado_...` |
| Cuota diaria de Instagram | Consulta antes de crear | `test_cuota_agotada_no_crea_nada` |
| «Publicado» sin comprobar | Verificación con permalink antes de devolver | `test_foto_publicada_y_verificada`, `test_exito_pero_sin_verificar_...` |
| Herramientas que cambian (`latest`) | Versión fijada con fecha, configurable | `test_execute_envia_clave_version_...`, `test_version_del_toolkit_configurable` |
| Herramientas obsoletas | Lista negra y lista blanca de argumentos | `test_contrato_herramientas.py` |
| Fuga de clave o de datos de clientes (logs de 1 año) | Clave solo en SecretStore y en la cabecera a su host; argumentos en lista blanca; textos de error fijos; auditoría solo con IDs | `test_la_clave_nunca_aparece_en_errores_ni_logs`, `test_la_clave_y_los_argumentos_no_se_filtran`, `test_guardar_clave_...` |
| SSRF o clave enviada a otro host | Lista blanca exacta; subida prefirmada solo a hosts con la forma exacta de S3 (`bucket.s3.region.amazonaws.com`), R2 (`<32 hex>.r2.cloudflarestorage.com`) o Azure (`cuenta.blob.core.windows.net`), sin clave y sin redirecciones; el bucket concreto se fijará en el piloto P-23 | `test_red_segura.py` |
| Modo real encendido por error | El simulador es el predeterminado; el publicador real se niega sin `modo_real` | `test_simulador_y_registro.py` |
| Publicar sin aprobación (ADR-021) | El motor solo invoca al publicador con trabajos aprobados; los paquetes asistidos exigen aprobación | `test_sin_aprobacion_no_se_prepara_nada` |
| Servidor LAN / automatizar WhatsApp (T-09, T-65) | Paquete por Drive (`drive.file`); sin servidores | `test_asistidos.py` |

## Lo no confirmado (ajustar con la cuenta real)

Todo está centralizado para ajustarlo fácil: argumentos en `tools.py`, respuestas simuladas en
`tests/composio/fake_composio.py`, y la prueba de contrato `test_contrato_herramientas.py`.

1. Nombres exactos de parámetros: `ig_media_id`, `post_id`, `fields`, `metric`, `period`, `video_file`,
   `media_type`, `share_to_feed`, `video_state` y el listado de páginas.
2. Forma del objeto de archivo (`name`, `mimetype`, `s3key`) y de la subida: `/files/upload/request`
   está documentado (`toolkit_slug`, `tool_slug`, `filename`, `mimetype`, `md5` → `key`,
   `new_presigned_url`), pero **no** cómo se usa `key` en los argumentos de una herramienta.
3. Forma de `data` de las respuestas (se buscan `post_id`, `id`, `permalink_url`, `permalink` de forma
   tolerante) y del listado de `connected_accounts` (se asume `items` con `id`, `status`, `toolkit.slug`).
4. Herramienta para consultar el estado de un contenedor de Instagram (se deja que el publish espere).
5. Listado de medios de Instagram para resolver ambiguos (`INSTAGRAM_GET_IG_USER_MEDIA`) y la
   herramienta para obtener el `ig_user_id` (`INSTAGRAM_GET_USER_INFO`). Si no existen, el dueño puede
   escribir el `ig_user_id` a mano y el ambiguo de Instagram queda `INCIERTO` salvo que los logs lo aclaren.
6. Cómo y cuándo aparecen las ejecuciones en `/logs/tool_execution` (retraso) y si el detalle incluye
   la respuesta (`data.response`).
7. Versión del toolkit vigente (`20250909_00` es el ejemplo de la documentación).
8. Si `FACEBOOK_GET_POST` acepta el ID de un video o reel, y la visibilidad y duración de las URL
   temporales de los archivos.
9. Si la clave se puede limitar a una cuenta o a un toolkit (hoy: el aislamiento es el proyecto).
10. Qué cuenta cuenta como «llamada» en el plan gratuito.

## Cómo ajustar tras la primera prueba real

1. Con el modo real apagado, guarde la clave y elija cuentas (endpoints de arriba).
2. Pruebe una lectura: `GET /api/composio/accounts` confirma la forma de `connected_accounts`.
3. Con el modo real encendido solo para Facebook (`GET /api/real-mode` lo muestra por red) y una publicación aprobada, revise en el registro de
   Composio los argumentos y la respuesta reales y corrija `tools.py` y el falso de pruebas si difieren.

## ScrapeCreators (Fuentes autorizadas, ADR-025)

Tres herramientas de **lectura** (`SCRAPECREATORS_LIST_INSTAGRAM_USER_POSTS`,
`..._LIST_FACEBOOK_PROFILE_POSTS`, `..._LIST_TIKTOK_PROFILE_VIDEOS`) con versión fija
`20261113_00` (`LOCKED_TOOLKIT_PREFIXES`: no se sustituye por la de `composio.config`). Requieren
una conexión `scrapecreators` en el proyecto Perchas. Detalle en `docs/fuentes-autorizadas.md`.
Lo no confirmado: la forma exacta de `data` de cada respuesta (parsers tolerantes en
`app/fuentes/parsers.py`) y la forma de los hosts de CDN (`app/fuentes/media_hosts.py`).

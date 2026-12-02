# Fuentes autorizadas (ADR-025)

Módulo separado de Competidores (que no se toca). El dueño registra cuentas de Instagram,
Facebook y TikTok de familiares que le dieron permiso; una vez al día la app lista sus
publicaciones nuevas con **ScrapeCreators vía Composio**, guarda el medio en Drive, escribe un
texto propio **sin crédito** a la fuente y deja la pieza **pendiente de aprobación** (ADR-021).
Diseño completo: `03_Arquitectura/Diseno Fuentes autorizadas.md` de la bóveda.

## Qué hace cada pieza (`backend/app/fuentes/`)

| Archivo | Función |
|---|---|
| `constants.py` | Constantes (no importa nada del proyecto). |
| `handles.py` | Normaliza la cuenta por red; nunca abre el enlace. |
| `media_hosts.py` | Forma exacta de los hosts de CDN por red (no confirmada: ajustar tras el piloto). |
| `parsers.py` | Respuesta de Composio a `SourcePost` (tolerante; los URL solo viven en memoria). |
| `provider.py` | `ScrapeCreatorsReader`: `discover()` (lecturas gratuitas) y `list_posts` (1 intento). |
| `status.py` | Estado de la conexión (caché de 10 min). |
| `budget.py` | Reserva del costo ANTES de llamar, aviso al 80 %, pausa al exceder. |
| `downloader.py` | Descarga con `SafeHttpClient`, tope 30 MB imagen / 100 MB video. |
| `drive_store.py` | Subida idempotente a `<raíz>/Fuentes autorizadas/<red - cuenta>/AAAA-MM/`. |
| `no_copy.py`, `copywriter.py` | Guardián anticopia y contexto para la IA. |
| `scheduling.py` | Hueco: franja + 90 min, 12 h a 5 días, respetando los límites del motor. |
| `pipeline.py` | Estados de cada publicación hasta la cola. |
| `runner.py`, `runtime.py` | Lectura diaria (06:30 Bogotá) y «Leer ahora»; montaje y job. |
| `service.py`, `repository.py` | Alta, pausa, baja, configuración; acceso a datos. |

API: `/api/fuentes` (`app/api/fuentes.py`). Migración `0009`. El alta y subir el presupuesto
piden el código F7-04 (`registrar_fuente`, `subir_presupuesto_fuentes`).

## Configuración (`settings["fuentes.config"]`)

`presupuesto_mensual_usd` 2.0, `costo_por_lectura_usd` 0.002, `hora_lectura` "06:30",
`max_piezas_por_dia` 2, `max_items_por_fuente` 3, `anticipacion_min_horas` 12,
`horizonte_max_dias` 5, `pausa_presupuesto_mes` null. Un valor ausente o inválido vuelve a estos.

## Puesta en marcha

1. Crear en el proyecto **Perchas** de Composio una conexión `scrapecreators` (clave API propia
   del dueño). Composio no ofrece autenticación gestionada para este toolkit; sin la conexión la
   herramienta responde 404 (código 1810) y la app NO llama a ninguna herramienta de pago.
2. En el panel: «Fuentes autorizadas» -> estado de la conexión debe decir «Conexión lista».
3. Registrar la fuente (declaración v1 + código de 6 dígitos).

## Decisiones de seguridad

* La lectura NO depende de `modo_real` (solo gobierna la publicación). Sus controles son la fuente
  registrada con código, el presupuesto y la conexión. Se aparta de T-43: lo valida el security-auditor.
* Herramientas de lectura en `ALLOWED_ARGS` (sin cursores); nunca en `WRITE_TOOLS`. La versión del
  toolkit (`20261113_00`) queda fijada aunque el dueño configure otra en `composio.config`.
* `ComposioClient` recibe `max_response_bytes` (8 MB) y `read_attempts` (1) solo para estas lecturas;
  por defecto valen lo de siempre.
* La cuenta de la fuente SÍ viaja a Composio/ScrapeCreators (es el argumento de la lectura). El
  nombre de quien dio el permiso solo vive en la base local y en la auditoría (HMAC). Ni la cuenta
  ni ese nombre van a la IA, a `posts.extra` ni a nombres de archivo; el texto de referencia que
  recibe la IA se limpia de la cuenta, la etiqueta, el nombre y los #hashtags, y
  `ai_generations.prompt` no guarda el bloque de referencia.
* Las piezas de fuentes siempre nacen `PENDIENTE_APROBACION` (`force_approval`), aunque la
  aprobación global esté apagada. La descarga no admite redirecciones y exige que el host FINAL
  también cumpla la forma exacta del CDN. La lectura se detiene con la pausa global del dueño.
* El costo es una estimación: conciliarlo a mano en el panel de ScrapeCreators.
* Riesgo aceptado: no se detecta el mismo video re-codificado que llega desde otra red.

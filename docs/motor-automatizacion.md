# Motor de automatización (Fase 2)

Código en `backend/app/automation/`; puerto de publicación en `app/integrations/base.py`;
simulador en `app/integrations/simulator/`. Controles F2-01..F2-07 del modelo de amenazas
(T-40..T-44). **Modo real apagado por defecto:** el motor solo usa el simulador.
**Aprobación del dueño por publicación (ADR-021, P-20):** el motor nunca publica sin una aprobación
válida; ver la sección «Aprobación del dueño» y `docs/aprobaciones.md`.

## Estados de un trabajo (máquina de estados explícita)

```mermaid
stateDiagram-v2
    [*] --> PENDIENTE_APROBACION: encolar una publicación (ADR-021)
    [*] --> PENDIENTE: encolar (pendiente)
    [*] --> PROGRAMADO: encolar (solo con la aprobación desactivada)
    PENDIENTE_APROBACION --> PROGRAMADO: el dueño aprueba (guarda la huella)
    PENDIENTE_APROBACION --> OMITIDO: rechazada, o llegó la hora sin aprobar
    PENDIENTE --> PROGRAMADO
    PENDIENTE --> PENDIENTE_APROBACION
    PENDIENTE --> OMITIDO
    PROGRAMADO --> PENDIENTE_APROBACION: cambió algo / falta la aprobación / editó el texto
    REPROGRAMADO --> PENDIENTE_APROBACION: ídem
    PROCESANDO --> PENDIENTE_APROBACION: ídem (el worker no publica)
    PROGRAMADO --> PROCESANDO: reclamo atómico (bloqueo)
    PROGRAMADO --> REPROGRAMADO
    PROGRAMADO --> OMITIDO
    REPROGRAMADO --> PROCESANDO: reclamo atómico
    REPROGRAMADO --> OMITIDO
    PROCESANDO --> PUBLICADO
    PROCESANDO --> FALLIDO: permanente / reintentos agotados / sin verificar
    PROCESANDO --> REPROGRAMADO: reintento con espera, límite, pausa, bloqueo vencido
    PROCESANDO --> OMITIDO: promoción caducada, límite 0, sin hueco
    FALLIDO --> REPROGRAMADO: reintento manual (/api/errors/{id}/retry)
    PUBLICADO --> [*]
    OMITIDO --> [*]
```

`PENDIENTE_APROBACION` es un estado **activo** (cuenta en el índice único por destino) pero **no
reclamable**: `claim_next` solo toma `PROGRAMADO`/`REPROGRAMADO`. Cualquier otra transición lanza
`InvalidTransitionError`. Cada transición escribe, en la misma
transacción, un evento en `job_events` (cadena HMAC con `k_audit`, M-05; se verifica al arrancar y,
si falla, se pausa) y un evento de auditoría, y refleja el estado en `post_targets`.

## Cola y bloqueo

* `idempotency_key = sha256(post_id | plataforma | franja)`, `UNIQUE` en la BD; `enqueue` devuelve el
  existente si la clave ya está.
* **Un trabajo activo por destino (A-01).** Índice único parcial `uq_jobs_publicar_activo_por_destino`
  sobre `jobs(post_target_id)` (`PUBLICAR` en `PENDIENTE/PENDIENTE_APROBACION/PROGRAMADO/PROCESANDO/
  REPROGRAMADO`, migraciones 0007 y 0008). `enqueue` devuelve el trabajo activo (o el que ya publicó) del destino aunque la
  franja sea otra, y lanza `ConflictError` si el destino ya está publicado sin trabajo. El reclamo y
  las transiciones no sobrescriben el espejo de un destino ya publicado, y el worker decide por
  `published_at/external_id` (no por el espejo): un segundo trabajo del mismo destino pasa a
  `OMITIDO` ("ya publicado por el trabajo X"). Defensa en profundidad: aunque el índice no exista,
  no hay doble publicación.
* `claim_next` usa `BEGIN IMMEDIATE` + `UPDATE ... WHERE status IN (...) AND (locked_until IS NULL OR
  locked_until <= ahora)` (compare-and-swap): dos workers nunca toman el mismo trabajo. Un solo
  worker por proceso (candado no bloqueante).
* Toda transición de un worker verifica que sigue siendo dueño (`locked_by`); si no, `LockLostError`.
* Un `PROCESANDO` con bloqueo vencido vuelve a `REPROGRAMADO` con `needs_verification`: **nunca se
  republica a ciegas**.

## Aprobación del dueño (ADR-021, `automation/approvals.py`)

**Regla:** ningún trabajo de publicación se publica sin una aprobación explícita y vigente del
dueño. Aplica igual en el simulador. El ajuste `aprobacion_por_publicacion` es `true` por defecto;
solo un `false` explícito la desactiva (valor ausente, corrupto o ilegible => se exige) y solo se
puede apagar con el código de confirmación de F7-04 (hoy no existe: ver Pendientes).

* **Nacimiento.** `JobQueue.enqueue` crea todo trabajo `PUBLICAR` en `PENDIENTE_APROBACION` (planificador,
  publicación manual y cualquier otro llamador: el cambio está en un único punto, así ninguno puede
  olvidarlo) y guarda `payload.franja_programada`. Avisa con UNA notificación por publicación.
  La recuperación no encola; reprograma lo ya aprobado.
* **Huella.** Al aprobar se guarda `payload.aprobacion = {huella, componentes, aprobado_en, sesion, firma}`.
  La huella es `sha256` de los componentes: `archivo` (id, md5 y tamaño del original en Drive, hash del
  adaptado por red, perfil), `texto` (texto final + hashtags), `red`, `hora` (la franja aprobada, no la
  hora técnica de un reintento), `promocion` (id, título, condiciones, vigencia, activa) y `campana`.
  `firma` es un HMAC con `k_audit` (si hay clave): una fila falsificada en la BD no vale.
* **Puerta del worker.** Antes de todo y otra vez justo antes de `publish.started`, el worker
  recalcula la huella. Falta la aprobación, firma inválida o huella distinta => `PROCESANDO ->
  PENDIENTE_APROBACION` (sin gastar el intento, se descarta el `container_id` viejo), notificación y
  `WorkResult("PENDIENTE_APROBACION")`; no se publica. Después siguen los validadores de siempre
  (`PromotionCampaignRevalidator` y `CopyRevalidator`): lo que falle ahí sigue siendo `OMITIDO` con su
  motivo (volver a aprobar no arreglaría una promoción vencida).
* **Caducidad.** `expire_overdue` (en cada `tick` y al arrancar) pasa a `OMITIDO` con el motivo
  «sin aprobación del dueño» todo pendiente cuya hora llegó, y avisa. Nunca se publica por defecto.
* **Barrido.** `enforce` (en cada `tick` y en la recuperación) devuelve a pendiente todo
  `PROGRAMADO`/`REPROGRAMADO` sin aprobación válida, revalidando dentro de la transacción para no
  quitarle el trabajo a un worker que ya lo reclamó.
* **Concurrencia.** Aprobar, rechazar, editar y publicar se serializan con `BEGIN IMMEDIATE`
  (`write_session`); el estado y la huella cambian en UNA transacción (`JobQueue.transition_in`). Editar
  o rechazar un trabajo `PROCESANDO` da 409 («se está enviando»). Dos aprobaciones simultáneas: gana una.
* **Planificación anticipada.** Con la aprobación activa, el disparo de una franja planifica la franja
  SIGUIENTE (si no, no habría tiempo de aprobar antes de su hora), y `start()` planifica la próxima al
  arrancar (`AutomationEngine.plan_ahead`). Con el ajuste desactivado se conserva el comportamiento anterior.
* **Recuperación.** Antes de nada, `enforce` + `expire_overdue`; lo aprobado conserva su aprobación al
  reprogramarse (la huella usa la franja aprobada). Lo viejo sin aprobación nunca sale.
* **Migración 0008.** Amplía los CHECK de estado, rehace el índice único parcial y pasa todo trabajo
  `PUBLICAR` en `PENDIENTE`/`PROGRAMADO`/`REPROGRAMADO` a `PENDIENTE_APROBACION` (decisión: ninguno tiene
  aprobación). No se escriben eventos encadenados en la migración (no hay clave HMAC). La bajada los deja en
  `PENDIENTE`, que el motor anterior no reclama.
* **Auditoría** (`audit_events`, HMAC): `approval.approved` (huella, componentes, sesión, hora),
  `approval.rejected`, `approval.text_edited` (hashes del texto antes/después y huella nueva),
  `approval.required`, `approval.expired`, `approval.package`, `approval.setting.enabled|disabled|disable_refused`.
  Cada una con su evento en `job_events` y la transición `automation.job.transition`.

## Flujo del worker (`worker.py`)

0. Aprobación (ver arriba): sin aprobación válida y vigente no se hace nada más.
1. Pausa (global, de plataforma, archivo `data\PAUSA`, bandera `app.state.automation_paused`;
   **si no se puede leer, pausado**).
2. Revalidación: vigencia de promoción y campaña (y los validadores que enchufen las fases 3 y 5).
3. Si hay `needs_verification`: `get_status` antes de nada; publicada -> `PUBLICADO`.
4. Límites duros contando en la BD.
5. `create_container` y se guarda `container_id` **antes** de publicar.
6. Verificación final: límites, disyuntor, se guarda `publish.started` y, lo último, la pausa.
7. `publish`; el error se clasifica:

| Clase | Qué pasa |
|---|---|
| Transitorio | Backoff `min(3600, 30·2^(n-1))` con jitter 50-100 %; tras 3 intentos, `FALLIDO` |
| Permanente | `FALLIDO` y error legible |
| Rate limit | Respeta `retry-after` (5 s a 6 h, +hasta 10 %); no gasta el intento ni cuenta para el disyuntor |
| Ambiguo (o desconocido) | Se consulta `get_status`: publicada -> `PUBLICADO`; no publicada -> se trata como transitorio; sin respuesta -> `REPROGRAMADO` solo para volver a comprobar (5 veces; luego `FALLIDO` pidiendo revisión manual). Jamás se vuelve a llamar a `publish` sin confirmar |

## Límites duros (`constants.py`, no configurables desde el panel)

| Límite | Valor | Notas |
|---|---|---|
| Contenidos originales por día local (Bogotá) | 4 | otro destino del mismo post no suma |
| Publicaciones por plataforma en 24 h móviles | 3 | |
| Separación entre publicaciones de una plataforma | 60 min | |
| Atrasadas al arrancar por plataforma | 1 | |
| Disyuntor | 6.º intento en 60 min o 3 fallos seguidos | pausa esa plataforma + notificación CRITICA |
| Salto de reloj | > 6 h entre dos latidos (reloj vs. monotónico), o retroceso > 10 min respecto a la marca de agua | pausa global; al arrancar solo si el reloj va *atrás* del último latido (un apagado largo lo gestiona la recuperación) |

**Reloj retrasado (M-01).** Los límites se evalúan con un "ahora efectivo" que nunca retrocede: el
mayor entre el reloj, la marca de agua monotónica guardada en el latido (`automation.heartbeat`,
campo `watermark`) y la última publicación conocida; la ventana de 24 h no tiene cota superior. Un
reloj atrasado (< 6 h o con saltos sucesivos pequeños) no se salta la separación de 60 min ni el tope
de 3 en 24 h, y un retroceso > 10 min respecto a la marca de agua pausa el motor.

**Reloj adelantado y luego corregido (R-01).** `published_at` se sella con `LimitChecker.stamp_now()`
(el "ahora efectivo", nunca menor que la marca de agua), no con el reloj crudo. Si el reloj salta
< 6 h hacia adelante, se corrige y el dueño reanuda, la publicación hecha cuenta como "reciente"
y el motor no vuelve a publicar en esa plataforma hasta que el reloj real supere la marca de agua
más 60 min (y el tope de 3 en 24 h sigue contando). Consecuencia: `published_at` puede quedar
unas horas "en el futuro" respecto del reloj corregido. Lo mismo vale para la recuperación.

El setting `limites` solo puede **bajar** estos valores; un valor mayor se acota y se audita.

## Recuperación al arrancar (`recovery.py`)

Libera bloqueos vencidos; para cada vencida (> 10 min): consulta si ya se publicó (`YA_PUBLICADA`),
evalúa vigencia (`OMITIR` si la promoción o campaña caducó), omite lo atrasado más de 48 h, deja salir
como máximo 1 por plataforma (la más reciente, `PUBLICAR_AHORA`, en 1 min) y reparte el resto en las
siguientes franjas libres (`REPROGRAMAR`, respetando límites; `OMITIR` si no hay hueco en 7 días).
Cada decisión va a `job_events` (`recovery.decision`, con motivo) y a la auditoría.

## Scheduler

APScheduler `BackgroundScheduler` en `America/Bogota`, dentro del lifespan de FastAPI
(`create_app(..., start_automation=True)`, como hace `run()`); se apaga con el servidor. Un `tick`
cada 15 s ejecuta la cola; un disparo cron por cada hora de `horarios` llama al `ContentPlanner`
(`NullContentPlanner` hasta la Fase 6) y encola con clave idempotente (con la aprobación activa, la
franja siguiente; ver arriba).

## Pausa

Estado persistente en `settings` (`automation.pause`, fuera del registro del panel). Emergencia:
`scripts\Pausar-Perchas.ps1` crea `data\PAUSA` (el motor la respeta aunque el panel no funcione).
`POST /api/automation/resume` se rechaza (409) si la cadena de auditoría o de `job_events` está rota,
o si existe `PAUSA`. La confirmación `{"confirmacion": true}` es provisional: en la Fase 7 pasa al
código de 6 dígitos (F7-04).

## API (formas del Contrato API)

`GET /api/automation`, `POST /api/automation/pause|resume`, `GET /api/system/status`,
`GET /api/errors`, `POST /api/errors/{id}/retry|reviewed` (204), `GET|PUT /api/schedule`,
`GET /api/posts?q&red&estado&orden=col:asc|desc&page&page_size` (orden por lista blanca
`titulo|red|estado|fecha`; solo ORM; el estado nuevo se muestra como `pendiente_aprobacion`).
`pause`/`resume` aceptan además `plataforma` opcional.

`/api/approvals` (aprobación del dueño; se instala con `install_approvals(app)` de
`app/approvals/wiring.py`, como `install_planning`): `GET ""`, `GET /count`, `GET /config`, `GET /{id}`,
`GET /{id}/archivo`, `POST /{id}/approve {huella?}`, `POST /{id}/reject {motivo?}`, `PUT /{id}/text {texto}`,
`POST /approve-batch {items:[{id,huella}]}`, `POST /activar`, `POST /desactivar {codigo?}`. Sesión +
Origin + CSRF en las mutaciones (middleware). El texto editado pasa SIEMPRE por `CopyValidator` con los
datos autorizados; si lo rechaza, 422 `texto_rechazado` con las razones y no se guarda. Detalle en
`docs/aprobaciones.md`.

## Pruebas

`backend/tests/automation/` (reloj `FixedClock`, `SimulatorPublisher`, sockets bloqueados). Las pruebas
de mecánica del motor trabajan con `aprobacion_por_publicacion` desactivado (fixture autouse de
`conftest.py`); la aprobación tiene `test_aprobacion_motor.py`, `tests/approvals/` (API) y
`tests/integration/test_migracion_0008_aprobacion.py`.

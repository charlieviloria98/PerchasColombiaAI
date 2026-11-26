# Motor de automatización (Fase 2)

Código en `backend/app/automation/`; puerto de publicación en `app/integrations/base.py`;
simulador en `app/integrations/simulator/`. Controles F2-01..F2-07 del modelo de amenazas
(T-40..T-44). **Modo real apagado por defecto:** el motor solo usa el simulador.

## Estados de un trabajo (máquina de estados explícita)

```mermaid
stateDiagram-v2
    [*] --> PENDIENTE: encolar (pendiente)
    [*] --> PROGRAMADO: encolar
    PENDIENTE --> PROGRAMADO
    PENDIENTE --> OMITIDO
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

Cualquier otra transición lanza `InvalidTransitionError`. Cada transición escribe, en la misma
transacción, un evento en `job_events` (cadena HMAC con `k_audit`, M-05; se verifica al arrancar y,
si falla, se pausa) y un evento de auditoría, y refleja el estado en `post_targets`.

## Cola y bloqueo

* `idempotency_key = sha256(post_id | plataforma | franja)`, `UNIQUE` en la BD; `enqueue` devuelve el
  existente si la clave ya está.
* **Un trabajo activo por destino (A-01).** Índice único parcial `uq_jobs_publicar_activo_por_destino`
  sobre `jobs(post_target_id)` (`PUBLICAR` en `PENDIENTE/PROGRAMADO/PROCESANDO/REPROGRAMADO`,
  migración 0007). `enqueue` devuelve el trabajo activo (o el que ya publicó) del destino aunque la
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

## Flujo del worker (`worker.py`)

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
(`NullContentPlanner` hasta la Fase 6) y encola con clave idempotente.

## Pausa

Estado persistente en `settings` (`automation.pause`, fuera del registro del panel). Emergencia:
`scripts\Pausar-Perchas.ps1` crea `data\PAUSA` (el motor la respeta aunque el panel no funcione).
`POST /api/automation/resume` se rechaza (409) si la cadena de auditoría o de `job_events` está rota,
o si existe `PAUSA`. La confirmación `{"confirmacion": true}` es provisional: en la Fase 7 pasa al
código de 4 dígitos (F7-04).

## API (formas del Contrato API)

`GET /api/automation`, `POST /api/automation/pause|resume`, `GET /api/system/status`,
`GET /api/errors`, `POST /api/errors/{id}/retry|reviewed` (204), `GET|PUT /api/schedule`,
`GET /api/posts?q&red&estado&orden=col:asc|desc&page&page_size` (orden por lista blanca
`titulo|red|estado|fecha`; solo ORM). `pause`/`resume` aceptan además `plataforma` opcional.

## Pruebas

`backend/tests/automation/` (reloj `FixedClock`, `SimulatorPublisher`, sockets bloqueados).

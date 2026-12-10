# Planificador, campañas, calendario y presupuesto (Fase 6)

Código en `backend/app/planning/`, servicios `campaign_*`, `priority_*`, `budget_*`,
`commercial_calendar_service`, `manual_post_service`; pruebas en `backend/tests/planning/`.
El planificador es **determinista y auditable**: sin azar, la misma entrada da la misma decisión.

## Enchufe

```python
# main.py, tras crear app.state.automation y app.state.copy_service_factory
from app.planning.wiring import install_planning
runtime = install_planning(app)   # routers + DeterministicContentPlanner en el motor
runtime.folders = ...             # CampaignFolderPort (Drive)
runtime.media_source = ...        # MediaSourcePort: copia local de un archivo del inventario
runtime.adapter = MediaAdapter(...)  # procesador multimedia (Fase 4)
runtime.facts_provider = ...      # AuthorizedFacts base (documento maestro aprobado)
```

Los puertos se leen en cada franja, así que pueden asignarse después. Sin `media_source` ninguna
red puede prepararse: todas quedan OMITIDAS con motivo (falla seguro). El router de presupuesto se
inserta antes de `PUT /api/settings/{clave}` (lo hace `install_planning`).

## Reglas, en orden de evaluación

Cada regla estrecha el conjunto de candidatos y deja una línea en el rastro
(`audit_events planner.decision`, `job_events planner.decision`, `posts.extra.decision`).
Una regla nunca vacía el conjunto "por gusto": si lo hiciera se registra y, según el caso, se relaja.

| # | Regla | Qué hace |
|---|---|---|
| R0 | Elegibilidad | Descarta archivos ya planificados hoy, sin categoría, de categorías excluidas por el administrador y usados en los últimos N días (`anti_repeticion_dias`, 14). Si no queda ninguno se **relaja** y se conservan los de uso más antiguo (se registra "RELAJADA"). |
| R1 | Campañas | Campaña ACTIVA, en fechas (inclusivas, día local Bogotá), con promoción vigente (o sin promociones), por prioridad desc. y cupo semanal (`min(max_per_week, max_campana_semana)`). Estrecha a sus archivos. |
| R2 | Prioridades | Pesos 0..100 por categoría. Peso 0 = no se elige (salvo campaña). |
| R3 | Temporada | Multiplica (`impulso_temporada`, 1.5) el peso de las categorías sugeridas por eventos del calendario dentro de su anticipación. |
| R4 | Reglas del administrador | `preferir` multiplica pesos; `excluir` actúa en R0. Son `priority_rules` protegidas (`params.tipo = regla_admin`). |
| R5 | Variedad | No repite la categoría anterior si hay alternativas. |
| R6 | Alternancia | Foto/video distinto del anterior si hay alternativas. |
| R7 | Reparto | Elige la categoría con mayor déficit frente a su cuota por pesos en la ventana de historial (`ventana_historial`, 20). |
| R8 | Rotación | El archivo menos usado y de uso más antiguo. |
| — | Desempate | `sha256(semilla \| archivo)` más bajo; `semilla = sha256("perchas-planificador\|" + franja UTC)`. |

Nota: con 2 categorías, R5 fuerza la alternancia y los pesos casi no pesan (así lo pide la regla).

Ejemplo de rastro (franja 2027-02-17T22:30Z): R5 "no se repite la categoría anterior (bordados)",
R6 "el anterior fue IMAGEN; se prefiere el otro tipo", R7 "déficit (dotaciones=1.20, estampados=1.40);
gana estampados", R8 desempate por semilla `47997ebc`.

## Preparación por franja

1. Idempotencia: si la franja ya tiene su post (`posts.extra.franja`) se devuelve el mismo.
2. Límite diario: no se planifica por encima de `max_contenidos_dia` (tope duro 8).
3. Reglas R0..R8 -> UN archivo (no se multiplica por redes).
4. Por red (campaña con `platforms` restringe): `MediaAdapter.adapt`; no adaptable -> red OMITIDA con
   motivo. Luego `CopyService.generate` en una sola llamada; descartado -> OMITIDA con motivo.
5. Si NINGUNA red puede recibir el archivo (y solo entonces) se sustituye por el siguiente candidato,
   hasta `max_sustituciones` (2), registrando `planner.file_discarded` y `planner.substitution`
   (archivo original, elegido y justificación). Nunca hay sustitución silenciosa.
6. Se crean `post` y `post_targets`; se encola un job por red viable con
   `idempotency_key = sha256(post_id|red|franja)` (la misma del motor, así no hay doble encolado).
   `media_files.last_used_at` y `use_count` se actualizan al planificar.

`post.caption` es el texto de la red MÁS restrictiva aprobada (cumple los límites de todas); las
variantes por red están en `posts.extra.variantes`.

### Aviso de franja vacía (2026-12-10)

Si una franja queda sin contenido (`planner.no_content` o `planner.exhausted`), además de la
auditoría se crea UNA notificación `ADVERTENCIA` por franja (`entity_type = planificador_franja`,
`entity_id = clave de la franja`; no se repite aunque se reintente la franja o se marque como
leída). El texto da el motivo más probable, en este orden: Google desconectado o con el permiso
caducado; sin archivos elegibles en el inventario; todas las categorías con peso 0 en Prioridades
y reglas; o, si se probaron archivos, que ninguno pudo prepararse para ninguna red. Lo hace
`planning/empty_slot_notice.py` (`EmptySlotNotifier`), enchufado como gancho opcional
`on_empty_slot` del `DeterministicContentPlanner`; un fallo del aviso nunca interrumpe el plan. El
Dashboard muestra estos avisos sin leer en «Avisos que requieren atención».

## Campañas y promociones

`/api/campaigns` (CRUD) y `/api/campaigns/{id}/promotions`. Estados del contrato:
`borrador|activa|finalizada` (`PAUSADA` interna se muestra como `borrador`). Al crear o activar se
pide `Campañas/AAAA/MM` al `CampaignFolderPort` (nulo por defecto; un fallo no impide guardar).
Una promoción vencida nunca se publica: R1 la excluye y el `Revalidator` del motor la vuelve a
comprobar al publicar. No se borran campañas/promociones con publicaciones (409): se finalizan.

## Calendario comercial

Tabla `commercial_calendar` (2026-2028), sembrada de forma idempotente. Cada fecha lleva `source`,
`rule` y `verified` (verificada / por confirmar). Carnaval (Pascua - 46 días; sáb-mar) y regreso a
clases (estimado, último lunes de enero) son **por confirmar**. Festivos con `holidays` (CO,
incluye Chiquinquirá, Ley 2578/2026). Propuestas: borradores con categorías y anticipación; nunca
crean descuentos ni ofertas (`GET /api/calendar/propuestas`).

## Presupuesto

`GET/PUT /api/settings/budget` `{semanal_cop, usado_cop?}`; `POST /api/settings/budget/gasto`
`{monto_cop, nota?}` registra gasto manual. Semana lunes-domingo (Bogotá); una semana nueva hereda
el tope y reinicia el gasto. `BudgetGuard(factory, clock).check(monto_cop) -> BudgetCheck`.
Solo es un registro: ningún código llama a la Marketing API (ADR-004).

## Ajustes de la IA

`PriorityAdjuster.apply([ProposedAdjustment(...)])`: solo categorías con regla `ai_adjustable`, dentro
de `[min_weight, max_weight]` (fuera de rango = rechazo, no recorte). Reglas protegidas
(`productos_prioritarios_obligatorios`, `limites_publicacion`, `precios`, `descuentos`, `horarios`,
`presupuesto_semanal` y las del administrador) nunca cambian. Todo queda en `priorities.ai_adjustment`.

## Publicación manual

`POST /api/posts/manual`: fecha futura con zona, archivo en inventario, `CopyValidator` obligatorio
por red, límites diarios (contenidos/día y por red en 24 h móviles), adaptación por red (omitidas con
motivo) y encolado con clave `sha256(manual|franja|red|archivo)`. En simulador queda marcada simulada.

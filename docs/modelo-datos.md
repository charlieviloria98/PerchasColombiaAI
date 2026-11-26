# Modelo de datos

Generado con `scripts/generar_modelo_datos.py` a partir de los modelos ORM (`backend/app/models`). Base de datos: SQLite en modo WAL, `%LOCALAPPDATA%\PerchasColombiaAI\data\perchas.db`. Migraciones: Alembic (`backend/migrations`).

Convenciones: fechas en UTC (`created_at`/`updated_at`); la conversión a America/Bogota ocurre solo en presentación y scheduler. Las tablas inmutables (`audit_events`, `job_events`) solo tienen `created_at`. Valores monetarios como enteros (COP en pesos; USD en micro-dólares).

Estados de `jobs` y `post_targets`: `PENDIENTE -> PROGRAMADO -> PROCESANDO -> PUBLICADO | FALLIDO | REPROGRAMADO | OMITIDO`.

## Diagrama entidad-relación

```mermaid
erDiagram
    posts |o--o{ ai_generations : "post_id"
    campaigns ||--o{ campaign_products : "campaign_id"
    media_files |o--o{ campaign_products : "media_id"
    content_categories |o--o{ campaign_products : "category_id"
    jobs ||--o{ job_events : "job_id"
    post_targets |o--o{ jobs : "post_target_id"
    content_categories |o--o{ media_files : "category_id"
    post_targets ||--o{ metrics : "post_target_id"
    secret_refs |o--o{ platform_accounts : "secret_ref_id"
    posts ||--o{ post_targets : "post_id"
    platform_accounts |o--o{ post_targets : "account_id"
    schedule_slots |o--o{ post_targets : "slot_id"
    media_files |o--o{ posts : "media_id"
    campaigns |o--o{ posts : "campaign_id"
    promotions |o--o{ posts : "promotion_id"
    content_categories |o--o{ posts : "category_id"
    content_categories |o--o{ priority_rules : "category_id"
    campaigns |o--o{ promotions : "campaign_id"
    ad_budget_weeks
    ai_usage_daily
    audit_events
    backups
    commercial_calendar
    competitors
    error_log
    master_doc_versions
    notifications
    settings
```

## Entidades

### `ad_budget_weeks`

Presupuesto semanal de publicidad (COP enteros) y gasto registrado.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `week_start` | DATE | no | único |
| `budget_cop` | INTEGER | no |  |
| `spent_cop` | INTEGER | no |  |
| `notes` | TEXT | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `ai_generations`

Cada generación de texto: prompt, datos comerciales usados, modelo, tokens y costo.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `post_id` | INTEGER | sí | FK -> posts.id, ON DELETE SET NULL |
| `purpose` | VARCHAR(60) | no |  |
| `model` | VARCHAR(100) | no |  |
| `prompt` | TEXT | no |  |
| `commercial_data` | JSON | sí |  |
| `response` | TEXT | sí |  |
| `status` | VARCHAR(24) | no | valores: `APROBADA`, `RECHAZADA`, `ERROR` |
| `validation_errors` | JSON | sí |  |
| `input_tokens` | INTEGER | no |  |
| `output_tokens` | INTEGER | no |  |
| `cost_micro_usd` | INTEGER | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Índice `ix_ai_generations_post_id` (post_id)

### `ai_usage_daily`

Uso diario de IA por modelo (tope de gasto).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `day` | DATE | no |  |
| `model` | VARCHAR(100) | no |  |
| `requests` | INTEGER | no |  |
| `input_tokens` | INTEGER | no |  |
| `output_tokens` | INTEGER | no |  |
| `cost_micro_usd` | INTEGER | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Único compuesto: (day, model)

### `audit_events`

Auditoría inmutable encadenada por hash SHA-256 (triggers impiden UPDATE/DELETE; `verify_chain()` detecta manipulación).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `created_at` | DATETIME | no |  |
| `actor` | VARCHAR(100) | no |  |
| `action` | VARCHAR(100) | no |  |
| `entity_type` | VARCHAR(100) | sí |  |
| `entity_id` | VARCHAR(100) | sí |  |
| `payload` | JSON | sí |  |
| `prev_hash` | VARCHAR(64) | no |  |
| `hash` | VARCHAR(64) | no | único |

- Índice `ix_audit_events_action` (action)

### `backups`

Respaldos (sin secretos) con hash SHA-256 de integridad.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `path` | VARCHAR(500) | no |  |
| `size_bytes` | INTEGER | sí |  |
| `sha256` | VARCHAR(64) | sí |  |
| `status` | VARCHAR(24) | no | valores: `EN_CURSO`, `COMPLETADO`, `FALLIDO` |
| `completed_at` | DATETIME | sí |  |
| `error` | TEXT | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `campaign_products`

Productos asociados a una campaña.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `campaign_id` | INTEGER | no | FK -> campaigns.id, ON DELETE CASCADE |
| `name` | VARCHAR(200) | no |  |
| `description` | TEXT | sí |  |
| `media_id` | INTEGER | sí | FK -> media_files.id |
| `category_id` | INTEGER | sí | FK -> content_categories.id |
| `active` | BOOLEAN | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Índice `ix_campaign_products_campaign_id` (campaign_id)

### `campaigns`

Campañas comerciales con vigencia y prioridad.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `name` | VARCHAR(200) | no |  |
| `description` | TEXT | sí |  |
| `status` | VARCHAR(24) | no | valores: `BORRADOR`, `ACTIVA`, `PAUSADA`, `FINALIZADA` |
| `starts_on` | DATE | sí |  |
| `ends_on` | DATE | sí |  |
| `drive_folder_id` | VARCHAR(200) | sí |  |
| `priority` | INTEGER | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `commercial_calendar`

Fechas comerciales y festivos de Colombia y Barranquilla.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `day` | DATE | no |  |
| `name` | VARCHAR(200) | no |  |
| `kind` | VARCHAR(24) | no | valores: `FESTIVO`, `COMERCIAL`, `LOCAL` |
| `region` | VARCHAR(60) | no |  |
| `relevance` | INTEGER | no |  |
| `source` | VARCHAR(200) | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Único compuesto: (day, name)
- Índice `ix_commercial_calendar_day` (day)

### `competitors`

Competidores (registro manual o sugeridos por la IA; solo fuentes públicas).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `name` | VARCHAR(200) | no |  |
| `platform` | VARCHAR(24) | sí | valores: `FACEBOOK`, `INSTAGRAM`, `TIKTOK`, `WHATSAPP` |
| `profile_url` | VARCHAR(500) | sí |  |
| `source` | VARCHAR(24) | no | valores: `MANUAL`, `SUGERIDO_IA` |
| `notes` | TEXT | sí |  |
| `active` | BOOLEAN | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `content_categories`

Categorías de contenido (bordados, estampados, dotaciones, camisas y polos).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `name` | VARCHAR(100) | no | único |
| `slug` | VARCHAR(100) | no | único |
| `drive_folder_id` | VARCHAR(200) | sí |  |
| `priority` | INTEGER | no |  |
| `active` | BOOLEAN | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `error_log`

Errores operativos ya redactados (sin secretos).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `created_at` | DATETIME | no |  |
| `source` | VARCHAR(100) | no |  |
| `code` | VARCHAR(100) | sí |  |
| `message` | TEXT | no |  |
| `context` | JSON | sí |  |
| `resolved` | BOOLEAN | no |  |

- Índice `ix_error_log_created_at` (created_at)

### `job_events`

Eventos inmutables de cada job, encadenados por hash SHA-256 (triggers impiden UPDATE/DELETE).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `job_id` | VARCHAR(36) | no | FK -> jobs.id, ON DELETE CASCADE |
| `created_at` | DATETIME | no |  |
| `event_type` | VARCHAR(60) | no |  |
| `from_status` | VARCHAR(24) | sí | valores: `PENDIENTE`, `PROGRAMADO`, `PROCESANDO`, `PUBLICADO`, `FALLIDO`, `REPROGRAMADO`, `OMITIDO` |
| `to_status` | VARCHAR(24) | sí | valores: `PENDIENTE`, `PROGRAMADO`, `PROCESANDO`, `PUBLICADO`, `FALLIDO`, `REPROGRAMADO`, `OMITIDO` |
| `detail` | JSON | sí |  |
| `prev_hash` | VARCHAR(64) | no |  |
| `hash` | VARCHAR(64) | no | único |

- Índice `ix_job_events_job_id` (job_id)

### `jobs`

Cola persistente de trabajos con `idempotency_key` único e índice (status, run_at).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | VARCHAR(36) | no | PK |
| `job_type` | VARCHAR(24) | no | valores: `PUBLICAR`, `SINCRONIZAR_DRIVE`, `LEER_DOCUMENTO_MAESTRO`, `GENERAR_TEXTO`, `OBTENER_METRICAS`, `RESPALDO` |
| `status` | VARCHAR(24) | no | valores: `PENDIENTE`, `PROGRAMADO`, `PROCESANDO`, `PUBLICADO`, `FALLIDO`, `REPROGRAMADO`, `OMITIDO` |
| `idempotency_key` | VARCHAR(200) | no | único |
| `run_at` | DATETIME | no |  |
| `attempts` | INTEGER | no |  |
| `max_attempts` | INTEGER | no |  |
| `locked_until` | DATETIME | sí |  |
| `locked_by` | VARCHAR(100) | sí |  |
| `post_target_id` | INTEGER | sí | FK -> post_targets.id, ON DELETE SET NULL |
| `payload` | JSON | sí |  |
| `last_error` | TEXT | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Índice `ix_jobs_post_target_id` (post_target_id)
- Índice `ix_jobs_status_run_at` (status, run_at)

### `master_doc_versions`

Versiones leídas del documento maestro, con hash, contenido y validez.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `doc_id` | VARCHAR(200) | no |  |
| `content_hash` | VARCHAR(64) | no |  |
| `content` | TEXT | no |  |
| `is_valid` | BOOLEAN | no |  |
| `validation_errors` | JSON | sí |  |
| `parsed` | JSON | sí |  |
| `fetched_at` | DATETIME | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Único compuesto: (doc_id, content_hash)

### `media_files`

Inventario de archivos de Google Drive. `drive_file_id` es único; los originales nunca se modifican.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `drive_file_id` | VARCHAR(200) | no | único |
| `name` | VARCHAR(300) | no |  |
| `md5` | VARCHAR(32) | sí |  |
| `media_type` | VARCHAR(24) | no | valores: `IMAGEN`, `VIDEO` |
| `mime_type` | VARCHAR(100) | sí |  |
| `size_bytes` | INTEGER | sí |  |
| `width` | INTEGER | sí |  |
| `height` | INTEGER | sí |  |
| `duration_seconds` | FLOAT | sí |  |
| `category_id` | INTEGER | sí | FK -> content_categories.id |
| `status` | VARCHAR(24) | no | valores: `ACTIVO`, `ELIMINADO_EN_DRIVE`, `NO_APTO` |
| `last_used_at` | DATETIME | sí |  |
| `use_count` | INTEGER | no |  |
| `drive_modified_at` | DATETIME | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Índice `ix_media_files_md5` (md5)

### `metrics`

Métricas por destino; `available=false` significa 'no disponible' (no se inventa).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `post_target_id` | INTEGER | no | FK -> post_targets.id, ON DELETE CASCADE |
| `platform` | VARCHAR(24) | no | valores: `FACEBOOK`, `INSTAGRAM`, `TIKTOK`, `WHATSAPP` |
| `name` | VARCHAR(60) | no |  |
| `value` | FLOAT | sí |  |
| `available` | BOOLEAN | no |  |
| `captured_at` | DATETIME | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Único compuesto: (post_target_id, name, captured_at)
- Índice `ix_metrics_post_target_id` (post_target_id)

### `notifications`

Notificaciones internas.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `level` | VARCHAR(24) | no | valores: `INFO`, `ADVERTENCIA`, `ERROR`, `CRITICA` |
| `title` | VARCHAR(200) | no |  |
| `message` | TEXT | no |  |
| `entity_type` | VARCHAR(100) | sí |  |
| `entity_id` | VARCHAR(100) | sí |  |
| `read_at` | DATETIME | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `platform_accounts`

Cuenta conectada (o simulada) de Facebook, Instagram, TikTok o WhatsApp.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `platform` | VARCHAR(24) | no | valores: `FACEBOOK`, `INSTAGRAM`, `TIKTOK`, `WHATSAPP` |
| `display_name` | VARCHAR(150) | no |  |
| `external_account_id` | VARCHAR(150) | sí |  |
| `secret_ref_id` | INTEGER | sí | FK -> secret_refs.id |
| `status` | VARCHAR(24) | no | valores: `DESCONECTADA`, `CONECTADA`, `EXPIRADA`, `ERROR` |
| `is_simulator` | BOOLEAN | no |  |
| `paused` | BOOLEAN | no |  |
| `extra` | JSON | sí |  |
| `notes` | TEXT | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Único compuesto: (platform, external_account_id)

### `post_targets`

Post x plataforma: estado, id externo y error. Único por (post_id, platform).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `post_id` | INTEGER | no | FK -> posts.id, ON DELETE CASCADE |
| `platform` | VARCHAR(24) | no | valores: `FACEBOOK`, `INSTAGRAM`, `TIKTOK`, `WHATSAPP` |
| `account_id` | INTEGER | sí | FK -> platform_accounts.id |
| `slot_id` | INTEGER | sí | FK -> schedule_slots.id |
| `status` | VARCHAR(24) | no | valores: `PENDIENTE`, `PROGRAMADO`, `PROCESANDO`, `PUBLICADO`, `FALLIDO`, `REPROGRAMADO`, `OMITIDO` |
| `scheduled_for` | DATETIME | sí |  |
| `published_at` | DATETIME | sí |  |
| `external_id` | VARCHAR(200) | sí |  |
| `error_code` | VARCHAR(100) | sí |  |
| `error_message` | TEXT | sí |  |
| `attempts` | INTEGER | no |  |
| `is_simulated` | BOOLEAN | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Único compuesto: (post_id, platform)
- Índice `ix_post_targets_scheduled_for` (scheduled_for)
- Índice `ix_post_targets_status` (status)

### `posts`

Contenido original: un medio y sus textos.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `media_id` | INTEGER | sí | FK -> media_files.id |
| `campaign_id` | INTEGER | sí | FK -> campaigns.id |
| `promotion_id` | INTEGER | sí | FK -> promotions.id |
| `category_id` | INTEGER | sí | FK -> content_categories.id |
| `caption` | TEXT | sí |  |
| `hashtags` | JSON | sí |  |
| `extra` | JSON | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Índice `ix_posts_campaign_id` (campaign_id)
- Índice `ix_posts_media_id` (media_id)

### `priority_rules`

Reglas de prioridad: protegidas o ajustables por la IA dentro de límites.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `name` | VARCHAR(150) | no | único |
| `description` | TEXT | sí |  |
| `category_id` | INTEGER | sí | FK -> content_categories.id |
| `protected` | BOOLEAN | no |  |
| `ai_adjustable` | BOOLEAN | no |  |
| `weight` | FLOAT | no |  |
| `min_weight` | FLOAT | no |  |
| `max_weight` | FLOAT | no |  |
| `params` | JSON | sí |  |
| `active` | BOOLEAN | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `promotions`

Promociones con condiciones autorizadas y vigencia (nunca se publican vencidas).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `campaign_id` | INTEGER | sí | FK -> campaigns.id, ON DELETE SET NULL |
| `title` | VARCHAR(200) | no |  |
| `authorized_conditions` | TEXT | no |  |
| `valid_from` | DATETIME | no |  |
| `valid_to` | DATETIME | no |  |
| `active` | BOOLEAN | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

- Índice `ix_promotions_campaign_id` (campaign_id)

### `schedule_slots`

Franjas horarias de publicación (hora local, zona America/Bogota).

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `name` | VARCHAR(100) | no |  |
| `time_of_day` | TIME | no |  |
| `timezone` | VARCHAR(64) | no |  |
| `weekdays` | JSON | no |  |
| `platform` | VARCHAR(24) | sí | valores: `FACEBOOK`, `INSTAGRAM`, `TIKTOK`, `WHATSAPP` |
| `active` | BOOLEAN | no |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `secret_refs`

Referencia a un secreto: solo el NOMBRE de la credencial en el Administrador de credenciales de Windows, nunca el valor.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `id` | INTEGER | no | PK |
| `name` | VARCHAR(150) | no | único |
| `purpose` | VARCHAR(300) | sí |  |
| `last_rotated_at` | DATETIME | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

### `settings`

Ajustes editables desde el panel (clave/valor JSON). Nunca contiene secretos.

| Columna | Tipo | Nulo | Notas |
|---|---|---|---|
| `key` | VARCHAR(100) | no | PK |
| `value` | JSON | sí |  |
| `description` | VARCHAR(300) | sí |  |
| `created_at` | DATETIME | no |  |
| `updated_at` | DATETIME | no |  |

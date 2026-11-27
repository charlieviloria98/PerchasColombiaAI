# Analítica, informes, competencia, notificaciones y respaldos (Fase 9)

Este documento tiene dos partes: la primera es para el dueño, en lenguaje sencillo; la segunda
son notas técnicas para quien mantenga el código.

---

## Parte 1. Guía para el dueño

### Qué verá en el panel

- **Inicio (dashboard):** cuántas publicaciones salen hoy, cuántas están programadas esta semana,
  errores por revisar, lo que lleva gastado en IA este mes y el presupuesto de publicidad.
- **Estadísticas:** alcance, interacciones y clics por red, y la evolución por día.
- **Informes:** cada semana y cada mes la app arma sola un informe con la comparación contra el
  periodo anterior. Puede descargarlo en CSV para abrirlo en Excel.
- **Recomendaciones:** ideas de la IA para mejorar qué y cuándo publicar.
- **Competencia:** su lista de competidores, escrita por usted.
- **Notificaciones:** avisos dentro del panel (nunca por correo).
- **Respaldos:** copias de seguridad cifradas.

### Métricas de TikTok y WhatsApp

Facebook e Instagram entregan sus cifras por conexión. TikTok y WhatsApp se publican a mano, así
que **usted escribe las cifras** (alcance, interacciones, guardados, comentarios, compartidos,
vistas, clics) de cada publicación. Lo que no escriba se muestra como "no disponible"; la app
nunca rellena con ceros ni inventa números.

### Cómo piensa la IA (y sus límites)

- Solo recibe **promedios** por red, categoría, franja y tipo de contenido. Nunca ve textos de
  sus publicaciones, nombres de campañas, teléfonos, clientes ni rutas de su equipo.
- **No recomienda con pocos datos.** Hasta que haya al menos 20 publicaciones con métricas
  (número que se puede cambiar) la pantalla dice "todavía no hay datos suficientes".
- Todo viene con los datos que lo sustentan y un nivel de confianza (baja, media o alta).
- Siempre se recuerda: **correlación no es causalidad.** "Los bordados tienen más interacción"
  no prueba que bordar más venda más; son ideas para probar.
- **Solo propone; usted decide.** Si propone subir o bajar el peso de una categoría, queda como
  propuesta y usted la acepta o la rechaza. La IA solo puede moverse dentro del rango que usted
  permite, y nunca toca precios, descuentos, horarios ni los límites de publicación.
- **Presupuesto de publicidad:** la app no compra anuncios. Si sugiere cuánto destinar, nunca
  supera lo que queda del tope semanal.
- Respeta el tope mensual de gasto de IA. Si se alcanza, lo avisa y deja de llamar a la IA.

### Competencia

Usted escribe el nombre, la red, el enlace público y sus notas. **La app nunca abre esos
enlaces** ni descarga nada de sitios de terceros. La IA puede sugerir, como texto, qué
conviene mirar usted mismo; no guarda nada sin que usted lo agregue.

### Respaldos (muy importante)

1. Cree un respaldo desde la pantalla de Respaldos. Elija una carpeta (un USB, otra unidad, una
   carpeta sincronizada) o deje la carpeta de la app.
2. Escriba una **frase de paso** de al menos 12 caracteres. **La app no la guarda.**
   **Si la olvida, el respaldo NO se puede recuperar.** Anótela en un gestor de contraseñas o
   en papel, en un lugar seguro.
3. El archivo queda cifrado. Dentro van sus datos y ajustes. **No van las claves ni los
   permisos de conexión** (Claude, Composio, Google...): tras restaurar en otro equipo hay que
   **volver a conectar las cuentas**.
4. Use "Validar" de vez en cuando; con la frase de paso comprueba todo el contenido.
5. **Restaurar** reemplaza la información actual. Por seguridad la app: pausa las
   publicaciones, guarda antes un respaldo automático de lo que tenía, comprueba que el archivo
   no esté alterado, y al terminar **deja todo en pausa**. Lo que estaba vencido se marca como
   "omitido" para que no salga de golpe. Revise y reanude usted.
   Para confirmar debe escribir `RESTAURAR`.

No se permite guardar respaldos en carpetas del sistema (Windows, Program Files...), en las
carpetas internas de la app, ni en enlaces especiales. Las carpetas de red exigen confirmación.

### Notificaciones

Puede apagar los avisos de **errores**, de **presupuesto** y el **resumen semanal**. Los avisos de
seguridad y los que necesitan una decisión suya (aprobaciones, cambios sensibles del documento
maestro, respaldos) siempre llegan.

---

## Parte 2. Notas técnicas

### Endpoints (todos con sesión; los que cambian estado, con `X-CSRF-Token`)

| Ruta | Descripción |
|---|---|
| GET `/api/dashboard/summary` | Forma del Contrato API (`proximas` = `Post[]`). |
| GET `/api/stats?desde&hasta` | `{por_red, serie}`; solo redes con lecturas. |
| GET `/api/analytics/metrics?por=red\|categoria\|franja\|tipo\|campana&periodo=semana\|mes&anterior` | Agregados + comparación con el periodo previo. |
| POST `/api/analytics/metrics/manual` | Métricas manuales de TikTok / WhatsApp. |
| POST `/api/analytics/metrics/refresh` | Ejecuta ya la lectura por API. |
| GET / POST `/api/analytics/recommendations[/generate]` | Última corrida / generar. |
| GET `/api/analytics/proposals?estado` · POST `.../{id}/accept` · `.../{id}/reject` | Propuestas de pesos y presupuesto. |
| GET / PUT `/api/analytics/config` | `{muestra_minima}` (5 a 1000, por omisión 20). |
| GET `/api/reports` · POST `/api/reports/generate` · GET `/api/reports/{id}` · GET `/api/reports/{id}/export.csv` | Informes y CSV. |
| GET / POST `/api/competitors` · PUT / DELETE `/api/competitors/{id}` · POST `/api/competitors/suggestions` | Competencia. |
| GET `/api/notifications/unread` · GET `/api/notifications` · POST `/api/notifications/{id}/read` · POST `/api/notifications/read-all` | Notificaciones. |
| GET / PUT `/api/settings/notifications` | `{errores, presupuesto, resumen_semanal}` (booleanos estrictos). |
| GET / POST `/api/backups` · GET `/api/backups/destinations` · POST `/api/backups/import` · POST `/api/backups/{id}/validate` · POST `/api/backups/{id}/restore` | Respaldos. |

Cuerpos de respaldos: crear `{frase_de_paso (mínimo 12 caracteres), destino?, codigo?}`: `destino` es una
ruta absoluta local; **las rutas de red (UNC o unidades de red) se rechazan** y cualquier destino distinto de
la carpeta de respaldos de la app exige el código F7-04 (428 sin código); `GET /api/backups/destinations`
→ `{sugeridos:[{ruta, etiqueta}]}` (Documentos\Respaldos Perchas y unidades extraíbles);
`POST /api/backups/import` (multipart, campo `archivo`, `.pcbk`, máximo 256 MB) → `{id, creado_en,
tamano_bytes, valido}`; tras restaurar se fuerzan el modo real apagado en todas las redes y la aprobación
por publicación activa; validar `{frase_de_paso?}`
(sin frase solo se comprueba la huella del archivo); restaurar `{confirmacion:"RESTAURAR",
frase_de_paso, codigo?}`.

### Instalación

```python
from app.analytics.wiring import install_analytics
install_analytics(app)          # después de install_planning(app)
# jobs: en el lifespan, junto a automation.start:
app.state.analytics.start_jobs(app)     # y al apagar: app.state.analytics.stop_jobs()
# o sobre un BackgroundScheduler existente:
# from app.analytics.wiring import register_analytics_jobs; register_analytics_jobs(scheduler, app)
```

Puertos que se asignan sobre `app.state.analytics` y se leen en cada uso:
`metrics_source` (por omisión `SimulatedMetricsSource`; la Fase 8 pone `ComposioMetricsSource`,
con `fetch(post_ref: PostRef) -> MetricsReading`) y `confirmation_verifier(code) -> bool`
(código F7-04).

Jobs: métricas cada 6 h (`:15`), informes a diario a las 06:10 (genera la última semana y el
último mes terminados si faltan; idempotente) y escaneo de avisos cada 10 min.

### Datos

No hay migración nueva. Se usan las tablas existentes: `metrics` (normalizada: nombre, valor,
`available`, `captured_at`; gana la última captura), `competitors`, `notifications`, `backups`.
Los informes, la última corrida de la IA, las propuestas y las preferencias viven en `settings`
con claves propias (`report.*`, `analytics.*`, `notificaciones`) que NO están en el registro del
panel, así que `PUT /api/settings/{clave}` no puede escribirlas. Limitación: un competidor
tiene una sola red (`red`); para varias redes se crean varias entradas.

### Respaldo: formato y controles

`MAGIC | largo cabecera | cabecera JSON | nonce | AES-256-GCM(contenedor)` con la cabecera como
datos autenticados. Clave: scrypt (N=2^15, r=8, p=1) de la frase normalizada NFKC; sal y nonce
nuevos en cada archivo. Al leer, los parámetros de scrypt se acotan (N entre 2^14 y 2^16). El
contenedor interno tiene un manifiesto con SHA-256 y **solo dos entradas de nombre fijo**
(`database.sqlite`, `settings.json`): no es un ZIP ni usa rutas, así que no hay zip-slip.
La copia de la base usa `sqlite3.Connection.backup` (consistente con la app en marcha); en la
copia se borran los ajustes con nombre de secreto y se hace `VACUUM`. El archivo se crea con
`open(..., "xb")` (nunca sobrescribe) y su SHA-256 queda en `backups.sha256`.

Restauración (`BackupService.restore`): palabra `RESTAURAR` + código F7-04 si hay verificador;
huella del archivo; descifrado (etiqueta AEAD); manifiesto y huellas; apertura en solo lectura
con `SQLITE_DBCONFIG_DEFENSIVE` y `trusted_schema=OFF`; `integrity_check`; `foreign_key_check`;
revisión de Alembic igual a la actual; comparación del esquema (`sqlite_master`: tablas,
índices y triggers, con las definiciones de tabla ordenadas porque Alembic puede emitir las
restricciones en distinto orden) contra una base recién migrada; rangos de configuración
(prioridades, presupuesto y límites duros). La cadena de auditoría solo da AVISO si no se puede
verificar con la clave local (un respaldo hecho en otro equipo no puede coincidir). Después:
pausa la automatización, respaldo previo automático, reemplazo con la API de backup, cierre del
pool de conexiones, nueva pausa persistente en la base restaurada, jobs vencidos a `OMITIDO`
por la máquina de estados, auditoría y notificación crítica. Si el cierre falla se activa la
pausa de emergencia (`app.state.automation_paused`).

### Controles F9-xx

| Control | Archivo | Prueba |
|---|---|---|
| F9-01 cifrado AES-GCM + KDF, nada en claro, frase incorrecta | `app/backups/crypto.py`, `service.py` | `tests/analytics/test_backups_crypto.py`, `test_backups_service.py::test_el_respaldo_no_contiene_secretos_ni_nada_en_claro`, `::test_frase_incorrecta_no_toca_nada` |
| F9-02 validación y archivos manipulados | `app/backups/service.py`, `container.py` | `test_backups_service.py` (huella, manifiesto, esquema, trigger, versión, rangos, base corrupta), `test_backups_crypto.py::test_zip_slip_*` |
| F9-03 restaurar pausa y omite lo vencido | `app/backups/service.py` | `test_backups_service.py::test_respaldo_y_restauracion_ida_y_vuelta_en_modo_seguro` |
| F9-04 destino validado, nombre generado, sin sobrescribir | `app/backups/destination.py` | `test_destinos_peligrosos_*`, `test_los_nombres_los_genera_la_app_*`, `test_enlaces_y_uniones_*` |
| F9-05 competencia sin red | `app/competitors/service.py` | `test_competitors_notifications.py::test_f9_05_*` |
| F9-06 avisos de seguridad y redacción | `app/services/notification_events.py` | `test_competitors_notifications.py::test_f9_06_*` (un caso por tipo) |
| F9-07 verificar historial | pertenece a la Fase 1/2 (`verify_chain`); no se duplica aquí | — |
| F9-08 texto plano de las recomendaciones | `app/analytics/recommendations.py` (`clean_text`) | `test_recommendations.py` (la interfaz debe mostrarlo como texto, regla F7-01) |
| CSV sin inyección | `app/reports/csv_export.py` | `test_api_dashboard_reports.py::test_csv_sin_inyeccion_de_formulas` |
| Solo agregados a la IA / sin muestra no hay recomendación | `app/analytics/recommendations.py` | `test_recommendations.py` |
| Pesos solo dentro de rango (`PriorityAdjuster`) y presupuesto (`BudgetGuard`) | `app/analytics/recommendations.py` | `test_recommendations.py::test_un_ajuste_fuera_de_rango_*`, `::test_propuesta_de_presupuesto_*` |

### Pendientes y decisiones abiertas

- **F7-04 (código de confirmación):** aún no existe en la app. La restauración exige hoy la
  palabra `RESTAURAR`; cuando exista, basta asignar `app.state.analytics.confirmation_verifier`.
- Argon2id (F9-01 original) se sustituyó por **scrypt** (`cryptography` 50.0.2 fijada con hashes
  en `requirements*.txt`; Argon2id exigiría otra dependencia).
- `last_backup_at()` está listo para el campo `ultimo_respaldo` de `GET /api/settings`, que
  pertenece a otro módulo.
- La clave `k_audit` no viaja en el respaldo: tras restaurar en otro equipo la cadena de
  auditoría anterior no se podrá verificar (solo aviso).

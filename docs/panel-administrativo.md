# Panel administrativo (Fase 7b)

Código en `frontend/src`. Pantallas con carga bajo demanda (`App.tsx`), conectadas a los endpoints
reales de `backend/app/api`. Todo texto para la persona usuaria está en español y trato de usted.

## Las 12 pantallas obligatorias

| # | Pantalla | Ruta | Estado |
|---|---|---|---|
| 1 | Dashboard con estadísticas | `/` | Existía (7a) |
| 2 | Calendario de publicaciones | `/calendario` | Existía (7a) |
| 3 | Historial de publicaciones | `/historial` | Existía (7a) |
| 4 | Explorador de Drive | `/drive` | Existía (7a); la raíz y el mapa de categorías se eligen en Conexiones |
| 5 | Horarios y frecuencia | `/horarios` | Existía; ahora pide código al guardar si el programa lo exige |
| 6 | Prioridades comerciales | `/prioridades` | Extendida a «Prioridades y reglas» (límites diarios + reglas del administrador) |
| 7 | Conexión y estado de redes | `/redes` | Reescrita su fuente de datos (`/api/system/status`, no existe `/api/networks`) + `/conexiones` |
| 8 | Pausa y reanudación | `/control` | Existía; pausar/reanudar envían `confirmacion:true` y reanudar admite código |
| 9 | Registro de errores | `/errores` | Existía (7a) |
| 10 | Estadísticas | `/estadisticas` | Existía; ampliada por `/analitica` |
| 11 | Publicación manual | `/publicar` | Existía (7a) |
| 12 | Campañas | `/campanas` | Existía (7a) |

Además: Por aprobar (`/aprobaciones`), y las nuevas **Conexiones**, **Analítica**, **Competidores**,
**Notificaciones**, **Respaldos** y **Política de privacidad** (`/privacidad`).

## Indicadores globales (cabecera)
Drive, IA Claude, Facebook, Instagram (Composio), TikTok, WhatsApp y motor (de `/api/system/status`),
botón de pausa/reanudación, cinta amarilla SIMULADOR (el amarillo se usa solo ahí), contador
«Por aprobar» (`/api/approvals/count`) y campana de notificaciones.

## Avisos del Dashboard (2026-12-10)
`components/dashboard/DashboardAvisos.tsx` lee `GET /api/notifications?solo_no_leidas=true` (sin
endpoint nuevo) y destaca los avisos sin leer con `entidad` `google_reauth` (Google pide
reconexión; enlaza a Conexiones) y `planificador_franja` (franja sin publicación con su motivo).
Si no hay ninguno, no ocupa espacio. Se marcan como leídos desde Notificaciones.

## Código de confirmación (F7-04 / P-31)
- `frontend/src/api/confirmation.ts`: único módulo que conoce `POST /api/confirmation/request {accion}`
  -> `{expira_en_segundos, donde}`. El código se lee en la ventana del lanzador, no en el navegador.
- `components/ui/ConfirmationCodeDialog.tsx`: diálogo accesible (pedir código, escribirlo, enviar).
- `components/ui/CodeGate.tsx`: `useCodeGate()` intenta la acción sin código y, si el backend
  responde 428, abre el diálogo y reintenta con `codigo`. Se usa en reanudar, horarios, límites y
  desconectar Google/Composio. «Desactivar aprobación por publicación» (Configuración, Aprobación) y
  «Restaurar respaldo» usan el diálogo directamente.

## Pendientes
- Verificación visual en navegador a 360, 768 y 1440 px y con axe (no hay navegador en esta sesión).
- `POST /api/competitors/suggestions` (sugerencias de la IA) aún sin pantalla.
- `docs/legal/politica-de-privacidad.md` está copiada en `frontend/src/legal/`; hay que mantenerlas
  iguales. Sigue en BORRADOR con campos `[PENDIENTE]` hasta la revisión de un abogado.
- Las claves `franja` de las reglas del administrador: el backend valida `HH:MM`; confirmar con el
  planificador que coincide con las etiquetas de franja que compara.

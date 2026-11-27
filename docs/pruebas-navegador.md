# Pruebas de navegador y accesibilidad del panel (P-36)

Pruebas de extremo a extremo con Playwright sobre **Microsoft Edge ya instalado** (`channel: 'msedge'`; no se descarga ningún navegador) y axe-core, contra el backend real en **modo SIMULADOR**, sin red externa.

## Cómo ejecutarlas

```powershell
cd frontend
npm run test:e2e                      # todo (compila el frontend, levanta el backend de prueba, corre, limpia)
npx playwright test 01-pantallas      # solo pantallas x tamaños + axe
npx playwright test 03 04             # solo flujos funcionales
```

Requisitos: `backend\.venv` creado (`scripts\install.ps1`) y Edge instalado. Variables opcionales:

| Variable | Efecto |
|---|---|
| `E2E_RESULTS_DIR` | Carpeta de capturas, informes axe y artefactos. Por omisión `%LOCALAPPDATA%\PerchasColombiaAI-e2e\resultados` (fuera del repo). |
| `E2E_PORT` | Puerto del backend de prueba. Por omisión uno aleatorio entre 20000 y 39999 (nunca 8765). |
| `E2E_DIST` | Carpeta con un build del frontend ya hecho (evita compilar). |
| `E2E_PANEL=backend` | El servidor de prueba NO sirve el panel: lo sirve el propio backend (para cuando `GET /` entregue el build). |
| `E2E_KEEP_DATA=1` | Conserva el directorio de datos temporal y la salida del backend para depurar. |

## Cómo funciona el entorno

- `frontend\e2e\global-setup.ts` compila el frontend en `resultados\dist` (no toca `frontend\dist`), elige un puerto libre y lanza `frontend\e2e\servidor_prueba.py` con el Python del venv, un directorio de datos temporal (`%TEMP%\perchas-e2e-datos-*`) y un almacén de secretos en memoria (no usa el Administrador de credenciales).
- **Token de arranque, igual que el lanzador**: el backend entrega el token con `FileBootstrapSink` (`<datos>\run\bootstrap.token`); el setup espera `/api/health`, lee el token, **borra el archivo**, lo canjea en `/bootstrap?t=...` y guarda la cookie de sesión `HttpOnly` como `storageState`. Host, Origin, CSRF, sesión y CSP del backend no se modifican.
- **Panel**: en esta versión `GET /` del backend devuelve una página provisional (no sirve `dist`). Por eso `servidor_prueba.py` monta el build dentro de la misma aplicación (mismo origen, mismas cabeceras y CSP, sin proxy). Cuando el backend sirva el panel, ejecutar con `E2E_PANEL=backend` y repetir todo: **el servido por el backend queda pendiente de probar**.
- Siembra 3 archivos de Drive simulados (imagen local generada) y una fuente de medios local, para poder crear publicaciones manuales sin Google. Google y Composio quedan desconectados; el servidor no hace peticiones externas (la prueba `05-sin-red` lo comprueba).
- Los códigos de confirmación se leen de la **salida del proceso del backend** (`<datos>\backend.salida.log`), no de la página.
- Al terminar, `global-teardown.ts` mata el árbol de procesos (`taskkill /T`) y borra los datos temporales.

## Qué cubre

| Archivo | Cobertura |
|---|---|
| `01-pantallas.spec.ts` | 21 pantallas (Dashboard, Por aprobar, Calendario, Publicación manual, Historial, Drive, Campañas, Prioridades, Competidores, Analítica, Estadísticas, Errores, Conexiones, Redes, Horarios, Control, Notificaciones, Respaldos, Configuración, Presupuesto, Privacidad) x 360x740, 768x1024 y 1440x900: sin errores de consola ni peticiones fallidas, sin desbordamiento horizontal, cinta SIMULADOR visible y amarilla, menú usable (botón táctil >= 40 px en móvil), captura de pantalla completa y axe-core (WCAG 2.0/2.1/2.2 A y AA + buenas prácticas; falla con violaciones serias/críticas y guarda todas en `axe\*.json`). |
| `02-teclado.spec.ts` | Tab con foco visible (primer Tab = "Saltar al contenido"), menú móvil y diálogo de código que atrapan el foco, Escape cierra y devuelve el foco. |
| `03-flujo-aprobacion.spec.ts` | Publicación manual (formulario y endpoint) -> Por aprobar con contador -> editar con teléfono no autorizado (error legible) -> texto válido -> aprobar -> Programado + SIMULADOR en Historial/Calendario; rechazar otra y comprobar su estado. |
| `04-codigo-confirmacion.spec.ts` | Cambiar horarios y reanudar la automatización (428): código erróneo -> error; correcto -> se aplica; el código no aparece en la página. |
| `05-sin-red.spec.ts` | Google y Composio se muestran como no conectados; ninguna petición sale de 127.0.0.1; servicios `sin_configurar` y simulados. |

Respuestas 409 de `/api/drive/folders` y de las miniaturas de Drive (Google desconectado) se tratan como esperadas.

## Resultados (HEAD faf3047 + cambios sin commitear de otros agentes, 27-nov-2026)

Resumen: 63 pruebas de pantalla (21 x 3 tamaños), 4 de teclado, 4 de flujo, 3 de código, 2 de sin-red. Pasan los flujos funcionales, la cinta SIMULADOR, la ausencia de desbordamiento horizontal y de errores de consola (salvo los 409 esperados). Fallan por defectos reales de la app:

| # | Hallazgo (app, no corregido) | Pantallas / tamaños | Gravedad |
|---|---|---|---|
| 1 | axe `label-content-name-mismatch` (WCAG 2.5.3): el enlace `header-pending` muestra "Por aprobar: N" pero su `aria-label` es "Por aprobar: nada pendiente" si N=0 (o texto distinto). | Las 21 pantallas a 768 y 1440 px (42 casos; a 360 el texto visible está oculto) | Seria |
| 2 | axe `scrollable-region-focusable` (WCAG 2.1.1): bloques con `overflow-x-auto` (`pre`/tablas) no son enfocables con teclado. | Privacidad y Conexiones a 360 px | Seria |
| 3 | axe `heading-order`: salto de nivel (h3 tras h1). | Presupuesto, 3 tamaños | Moderada |
| 4 | Foco sin indicador visible en un `input` (casillas de red del formulario de publicación manual). | `/publicar` | WCAG 2.4.7 |
| 5 | Al cerrar con Escape el diálogo del código (Horarios), el foco se pierde en `<body>` en vez de volver al botón que lo abrió. | `/horarios` | Usabilidad |
| 6 | Cuerpo del mensaje de texto inválido: correcto y legible, pero concatena varias reglas y el título de la tarjeta/Historial corta el texto a mitad de palabra ("...de traba"). | Por aprobar, Historial | Menor |
| 7 | Backend: `GET /` devuelve una página provisional; el panel no se sirve (corrección en curso por otro agente). | Backend | Bloqueante de despliegue |

Los informes axe completos (incluidas las violaciones no serias) quedan en `%LOCALAPPDATA%\PerchasColombiaAI-e2e\resultados\axe\`, las capturas en `...\capturas\` y el resumen en `...\resultado.json`. Nada de eso está en el repo.

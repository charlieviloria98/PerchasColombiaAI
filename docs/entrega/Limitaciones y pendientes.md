# Limitaciones y pendientes

Este documento es honesto a propósito: dice lo que la app **no hace**, lo que hace **con
limitaciones**, lo que **todavía no está confirmado** y los riesgos que usted acepta al usarla.
Está basado en el código, en los documentos del proyecto y en la lista de pendientes técnicos
(`Pendientes tecnicos.md`, en la bóveda de Obsidian) a la fecha 2026-11-27.

Estado general: la app se entrega en **modo SIMULADOR**. Nada se publica de verdad hasta que el modo
real se active red por red con `.\scripts\Activar-ModoReal.ps1 -Red facebook` (ver `Puesta en marcha.md`,
paso 9). La cinta amarilla **SIMULADOR** desaparece solo cuando alguna red está en real, y
**Conexiones > Publicación real** muestra qué redes lo están.

---

## 1. Lo que debe resolverse ANTES de usarla de verdad (bloqueantes)

| # | Qué pasa | Qué significa para usted | Quién lo resuelve |
|---|---|---|---|
| — | Resueltos en las correcciones de entrega: el programa **sirve el panel** en `/` (el instalador lo compila), la **clave de Claude** se guarda desde **Conexiones > Inteligencia artificial** y el **modo real se activa por red** con `scripts\Activar-ModoReal.ps1` (ADR-024). | Nada que hacer; ver `Puesta en marcha.md`. | — |

---

## 2. Lo que la app NO hace

- **No publica en TikTok.** Es asistido (decisión ADR-023): la app prepara el video adaptado y el
  texto en la carpeta de Drive **Para TikTok** y usted publica desde el celular. *Por qué:* se
  eligió no depender de la API de publicación de TikTok (que exige una auditoría de la aplicación)
  y mantener el costo en cero. El toolkit de TikTok en Composio se evaluará más adelante solo para
  anuncios.
- **No publica en WhatsApp.** Es asistido (ADR-009): archivo y texto quedan en la carpeta **Para
  WhatsApp**. *Por qué:* WhatsApp **no tiene API para publicar Estados**, y usar la versión de
  empresas por API desactiva las listas de difusión de la cuenta. El módulo de la API de WhatsApp
  existe pero está **apagado**. La app tampoco envía mensajes a clientes.
- **No compra anuncios.** El presupuesto de publicidad es solo un tope registrado y un recordatorio
  (ADR-004). No se conecta a la API de anuncios de Meta ni de TikTok.
- **No genera imágenes, videos ni precios.** La IA solo escribe texto, y solo con datos del documento
  maestro aprobado.
- **No lee ni visita sitios de competidores.** Solo guarda lo que usted anota.
- **No tiene contraseñas** (se entra con Google, solo con correos autorizados). Funciona solo en su
  computador. No se puede abrir desde el celular ni desde otra máquina.
- **No publica si el computador está apagado o la app cerrada.**
- **No recibe notificaciones por correo.** Los avisos son solo dentro del panel.
- **No publica sin su aprobación** (salvo que usted desactive esa protección, no recomendado).
- **No cambia ni borra sus archivos originales de Drive.**

---

## 3. Lo que hace con limitaciones

### Publicación y redes

- **Métricas de TikTok y WhatsApp: manuales.** Usted escribe las cifras en **Analítica > Registro
  manual**. Las de Facebook e Instagram llegan por Composio, y **solo con el modo real encendido**
  (en simulador son cifras de prueba).
- **Instagram y Facebook por Composio:** dependen de un tercero (Composio) y de su plan. El plan gratuito
  tiene 10 000 acciones al mes.
- **Instagram necesita una dirección pública temporal para la foto.** Composio la crea y la borra
  a las 24 horas aproximadamente. No está documentado quién podría verla mientras existe.
- **El modo real es global.** No existe un interruptor solo para Facebook. Para el piloto, usted solo
  aprueba Facebook en "Por aprobar".
- **Facebook: si una publicación queda INCIERTA**, la app no la reenvía sola (evita duplicados) y
  usted debe comprobar en la red.
- **Los textos son uno por red**, pero la nueva adaptación del archivo al momento de publicar es una
  mejora pendiente: se publica la copia aprobada.

### Música de fondo (15/12/2026)

- Solo funciona en **videos** que ya están en "Por aprobar". Las fotos no llevan música.
- Las canciones las sube usted (MP3 o M4A, hasta 30 MB y 15 minutos). Caben 200 canciones o 1 GB por
  cliente. La app no trae canciones ni usa el catálogo de Instagram, Facebook o TikTok.
- La app no sabe si usted tiene derechos sobre una canción: esa responsabilidad es suya.
- **Los respaldos no guardan las canciones** ni los videos ya mezclados. Conserve sus archivos originales.
- La copia preparada de cada video dura 7 días. Si ya caducó, la app no deja cambiar la música de ese
  video y se lo dice.
- Se mezcla un video a la vez por cliente, y dos como máximo en todo el programa.

### Parámetros de Composio sin confirmar hasta el piloto (pendiente P-23)

Se programaron según la documentación pública, pero **no se han probado con su cuenta real**. Se
ajustan con la primera prueba real en Facebook:

1. Nombres exactos de varios parámetros (`ig_media_id`, `post_id`, `fields`, `metric`, `period`,
   `video_file`, `media_type`, `share_to_feed`, `video_state` y el listado de páginas).
2. La forma exacta de entregar el archivo (campos `name`, `mimetype`, `s3key`) y cómo se usa la llave
   de subida.
3. La forma de las respuestas de Composio y del listado de cuentas conectadas.
4. La herramienta para consultar el estado de un contenedor de Instagram.
5. El listado de medios de Instagram para resolver publicaciones dudosas y la herramienta para obtener el
   identificador de la cuenta de Instagram. Si no existen, esa identificación se escribe a mano y una
   publicación dudosa de Instagram queda INCIERTA salvo que los registros la aclaren.
6. Cuándo y con qué retraso aparecen las acciones en los registros de Composio.
7. La versión vigente del conjunto de herramientas (hoy hay una fecha de ejemplo fijada).
8. Si se puede consultar una publicación de video o reel de Facebook con el mismo método, y cuánto dura
   la dirección temporal de los archivos.
9. Si la clave se puede limitar a una cuenta o a un servicio (hoy el aislamiento es el proyecto).
10. Qué cuenta como "acción" en el plan gratuito.

### Límites de las redes (pendiente P-10)

Los límites de tamaño, duración y proporción de **Facebook, TikTok y WhatsApp** están marcados como
**"no confirmados"** en los perfiles del procesador de multimedia (se usó un valor conservador).
Deben verificarse con la documentación oficial antes de activar el modo real.

### Google

- **Aviso de "app no verificada":** aparece al conectar. Es esperado y aceptado (decisión ADR-008).
- Si la aplicación de Google Cloud queda en "Pruebas", la conexión caduca cada 7 días.
- **Carpeta `Campañas/` (pendiente P-14):** el permiso `drive.file` podría no dejar a la app crear
  esa carpeta dentro de su carpeta raíz. No se ha probado con su cuenta real. Si falla, créela a mano.
- La lista de **editores autorizados** del documento maestro no tiene pantalla (se maneja solo por la
  API); por eso la app podría avisar de editores "no autorizados" que usted no puede registrar desde
  el panel. Google solo entrega la lista de permisos del documento a quien puede compartirlo.
- Las miniaturas se piden a un servidor de Google distinto (pendiente P-13); es una decisión que el
  auditor de seguridad debe valorar.

### El filtro de textos

- Es **una lista de reglas** (palabras, patrones, cifras): no entiende el sentido. Una frase engañosa
  pero sin cifras, palabras prohibidas ni enlaces podría pasar. **Por eso existe su aprobación.**
- Es muy estricto: en el banco de pruebas rechaza cerca de 1 de cada 65 textos legítimos (por ejemplo,
  cuando aparece la palabra "entrega" sin su contexto autorizado). Se mantiene a propósito.
- **Los precios no están ligados a un producto concreto** (pendiente P-35): el filtro sabe que `$45.000`
  es un precio autorizado, pero no a qué producto pertenece.
- Los horarios, años y tallas con número solo pasan si están en el documento maestro.
- Las promesas (envío, garantía, regalo...) funcionan como lista negra: es defensa adicional, no el
  control principal.

### Respaldos

- Los respaldos **no incluyen las claves** (Claude, Composio, Google): tras restaurar hay que reconectar.
- **No hay botón para importar un respaldo de otro computador.** La pantalla solo restaura los
  respaldos registrados en su propia base de datos; en una instalación nueva la lista está vacía.
- Si olvida la frase de paso, el respaldo **no se puede recuperar**.
- La pantalla pide "al menos 8 caracteres", pero el servidor exige 12.
- No hay selector de carpeta de destino en el panel: el respaldo se guarda en la carpeta de datos de la
  app; copie el archivo a un USB a mano.
- Tras restaurar en otro equipo, el historial de auditoría anterior no se puede verificar (solo
  aviso).

### Campañas, calendario y reglas

- **Campañas:** el panel solo crea campañas como **Borrador** (nombre, fechas, redes). No tiene botones
  para activarlas ni para agregarles promociones; esas funciones existen en el servidor, pero no tienen
  pantalla.
- **Propuestas de campaña por fecha comercial:** existen en el servidor, sin pantalla.
- **Calendario comercial:** cubre 2026 a 2028. El Carnaval y el regreso a clases son estimados ("por
  confirmar").
- **Control > Vencidas por decidir:** la lista para decidir una por una lo vencido no está conectada.
  La recuperación automática al arrancar sí funciona.
- **Competidores:** una sola red por competidor; las **sugerencias de la IA** para competencia no
  tienen pantalla (pendiente P-37).
- **Publicación manual:** no muestra aún los límites de caracteres de cada red en el campo de texto.

### Login y clientes (Etapas 1 y 2, 14/12/2026)

- **Cada cliente tiene sus propios datos** (Etapa 2): carpeta `%LOCALAPPDATA%\PerchasColombiaAI\clientes\<n.º>`
  con su base, respaldos, medios y motor de automatización, y sus propias claves en el Administrador de
  credenciales (`PerchasColombiaAI.cliente-<n.º>`). Perchas Colombia (cliente 1) sigue en la carpeta de
  siempre. Un cliente **hereda** de la plataforma solo la app OAuth de Google y la clave de Claude; Composio,
  la cuenta de Google conectada y la clave de auditoría son siempre propias.
- **Modo real y pausa por cliente:** `Activar-ModoReal.ps1 -Red facebook -Cliente <n.º>` (el número sale
  en la pantalla Clientes; sin `-Cliente` es Perchas). `Pausar-Perchas.ps1` pausa a **todos** los clientes.
- Cada cliente consume memoria y CPU (tiene su propio motor): pensado para pocos clientes por equipo.
- **Respaldos anteriores a la actualización del login no se pueden restaurar** después de actualizar,
  porque la restauración exige el mismo esquema. **Haga un respaldo nuevo justo después de actualizar.**
- Al restaurar un respaldo se restauran también los usuarios y clientes de ese momento; Perchas cierra
  las sesiones de quien ya no esté habilitado en la base restaurada.
- Las sesiones viven en memoria: al reiniciar Perchas hay que volver a entrar con Google.
- **La política de privacidad pública (v1.0) todavía no menciona el inicio de sesión con Google ni los
  negocios clientes.** El dueño debe publicar la v1.1 en `perchas-colombia-legal` con las secciones 4B,
  4C (incluido el borrado de un negocio cliente) y 8 del borrador 0.8, y la 4D si usa un servidor
  (`docs/legal/politica-de-privacidad.md`), antes de dar acceso a personas de
  otros negocios. Revisar también la pantalla de consentimiento de OAuth en Google Cloud (permisos
  `openid`, `email`, `profile`).
- **Textos legales del multicliente (borrador 0.5, 14/12/2026):** la política dice que los datos de cada
  negocio están separados, que el administrador puede entrar a su panel y que sus textos van a Claude
  con la cuenta de Perchas. Pendientes:
  - **Borrar un negocio cliente (hecho, 15/12/2026):** en **Clientes**, un cliente suspendido tiene
    **Borrar cliente** (pide su nombre y el código de confirmación). Borra su base, respaldos locales,
    medios, registros, claves (Google, Composio, su clave de Claude y su clave de auditoría) y los
    accesos de sus personas. **No** borra lo que está fuera de Perchas: lo publicado en sus redes, lo
    que hay en su Google Drive (carpetas y calendario creados por Perchas, respaldos que guardó allí) u
    otra carpeta, sus cuentas y registros en Composio ni el permiso que dio en su cuenta de Google; eso
    debe hacerlo el negocio. En la auditoría de la plataforma queda el evento «clientes.borrar» con el
    número del cliente y cuántas personas tenía (sin nombre ni correos); los registros anteriores
    (alta, suspensión, usuarios, inicios de sesión) siguen allí con números internos. **Los respaldos de
    la plataforma hechos antes del borrado siguen teniendo el nombre del cliente y los correos de sus
    personas**: si se restaura uno, el cliente y sus accesos reaparecen (sin sus datos) y hay que
    borrarlo de nuevo; bórrelos cuando ya no los necesite. Con el cliente suspendido no se puede entrar
    a su panel: si quiere entregarle un respaldo, hágalo antes de suspenderlo. Si el borrado falla (un
    archivo abierto), el cliente sigue suspendido y se puede reintentar. Pasos y modelo de respuesta al
    negocio: política de privacidad 0.8, secciones 4C y 8, y `docs/legal/avisos-en-la-app.md` §10.
  - **Google:** los negocios clientes conectan su Drive con la aplicación de Google de Perchas, que pide
    `drive.readonly` (permiso restringido). Para cuentas de otras personas, en modo «Pruebas» cada cuenta
    debe agregarse como usuario de prueba y la conexión caduca cada 7 días; para producción Google exige
    verificar la aplicación y, por el permiso restringido, una evaluación de seguridad. La decisión
    ADR-008 («app no verificada» aceptada) se tomó para uso propio y debe revisarse.
  - **Anthropic:** confirmar que las condiciones comerciales de la cuenta de Perchas permiten procesar
    contenido de otros negocios y quién paga ese consumo.
  - **Contrato con cada negocio cliente** (servicio, responsabilidades y, si aplica, encargo del
    tratamiento de datos): debe redactarlo un abogado.
- Personas de otros negocios: en el equipo el programa solo escucha en 127.0.0.1. Para el acceso
  remoto, el programa ya tiene **modo servidor** (Etapa 3, ADR-028): ver `Despliegue en servidor.md`.
  Publicarlo requiere las cuentas del dueño (hosting, dominio, cliente OAuth web de Google).
- Modo servidor: una sola instancia (sesiones en memoria), FFmpeg limitado por el contenedor (no por
  el Job Object de Windows) y códigos de confirmación en los registros del hosting.

### Instalación y equipo

- El instalador **solo acepta Python 3.12 en la ruta fija** `C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\python.exe`.
- **No hay acceso directo de escritorio:** se abre con `.\scripts\Iniciar-Perchas.ps1` desde PowerShell.
- El instalador **no comprueba FFmpeg** (pendiente P-03) ni compila el panel visual.
- Windows 10 con PowerShell 5.1; el panel se abre con Microsoft Edge (si no está, se usa otro navegador
  y se pierde la protección del perfil sin extensiones).
- La verificación completa (`verificar.ps1`) necesita gitleaks e Internet.

---

## 4. Pendientes técnicos abiertos

Tomados de `Pendientes tecnicos.md` (los que siguen abiertos o parciales).

| # | Pendiente | Gravedad / nota |
|---|---|---|
| P-01 | Las fotos se decodifican con Pillow **dentro del proceso principal** (no en un subproceso limitado). | **Alta residual.** Un archivo malicioso de Drive podría aprovechar un fallo de las librerías de imagen. Se mitiga con límites de tamaño y formatos, y porque el Drive es suyo. Debe cerrarse antes de usar el modo real con contenido de terceros. |
| P-02 | FFmpeg corre sin "Job Object" (límite de memoria de 2 GB), sin regla de firewall de salida y sin verificar un hash fijo del ejecutable. | **Alta residual**, igual que P-01. |
| P-03 | Verificar FFmpeg en `install.ps1`. | Abierto. |
| P-05 | Código de confirmación en todas las acciones críticas. | **Parcial:** reanudar, horarios, límites, desconexión, restaurar y desactivar la aprobación lo piden. **Pausar** no (a propósito). **Activar el modo real** sigue cerrado desde la API. |
| P-06 | Prueba manual del programador real con el lanzador. | Abierto. |
| P-07 | Añadir `pytest-socket` (pruebas sin red) a las dependencias de desarrollo con hash. | Abierto. |
| P-08 | Dos procesos de prueba colgados en el puerto 8765 (PID 1656 y 28296). | **Usted:** reinicie el computador o ciérrelos. |
| P-09 | BitLocker no estaba activo. | **Usted** (Puesta en marcha, paso 5). |
| P-10 | Verificar los límites "no confirmados" de Facebook, TikTok y WhatsApp. | Antes del modo real. |
| P-11 | Exención de la devolución de llamada de Google en el middleware. | Cerrado el 2026-11-27; **falta que el auditor la revise.** |
| P-13 | Miniaturas desde `lh3.googleusercontent.com`. | Valoración del auditor. |
| P-14 | `drive.file` y la carpeta `Campañas/`. | Probar con la cuenta real. |
| P-23 | Confirmar con la cuenta real de Composio los parámetros (lista en la sección 3). | Piloto con usted. |
| P-28 | Completar la política de privacidad y revisión del abogado. | **Usted** (Puesta en marcha, paso 7). |
| P-34 | La prueba de velocidad del filtro falla a veces con el computador cargado. | Para que `verificar.ps1` sea estable. |
| P-35 | Ligar precio y producto en el documento maestro. | Mejora futura. |
| P-36 | Verificación visual con un navegador real a 360, 768 y 1440 px, y con la herramienta de accesibilidad (axe). | Abierto. |
| P-37 | Pantalla para las sugerencias de competencia. | Abierto. |

Observación: en `Pendientes tecnicos.md` figuran P-25 (pantalla de Composio), P-29 (avisos legales en el
panel) y P-31 (botón "Desactivar" de la aprobación) como no cerrados, pero el panel **ya los incluye**
(Conexiones > Composio; los avisos con enlace a la política; Configuración > Aprobación). La lista debe
actualizarse.

---

## 5. Riesgos residuales que usted acepta

Estos riesgos ya están analizados en el modelo de amenazas y se aceptan al usar la app:

1. **Un programa malicioso que corra con su usuario de Windows** puede leer las claves guardadas y
   operar la app. Mitigación: BitLocker, antivirus (Defender), poder revocar rápido (sección 7 de la
   `Guia de mantenimiento.md`) y un registro de auditoría con firma.
2. **El historial no identifica personas**: las acciones se atribuyen a la sesión del panel, no a un
   usuario.
3. **El filtro de textos no entiende el significado** (ver arriba). Su aprobación es el control final.
4. **Pantalla de "app no verificada" de Google.** Aceptada para uso propio.
5. **Instagram necesita una dirección pública temporal** para la foto: está accesible para quien
   conozca esa dirección durante un tiempo limitado (el informe habla de 1 hora; el diseño de Composio
   indica hasta 24 horas). Es contenido que se va a publicar de todos modos.
6. **Composio es un tercero de confianza**: guarda el acceso a Instagram y Facebook y un registro de
   cada acción por **1 año** (con el texto publicado). Tuvo un incidente de seguridad en mayo de 2026.
   Se reduce con el proyecto exclusivo, la clave de alcance mínimo y la posibilidad de revocar.
7. **Anthropic (Claude) recibe el texto del negocio y promedios**, nunca datos de compradores. El texto
   de los negocios clientes también se envía con la cuenta de Perchas, salvo que registren su propia clave.
8. **Dependencia de servicios externos:** si Google, Composio o Anthropic fallan o cambian sus
   condiciones, la app deja de funcionar total o parcialmente.
9. **Un solo computador:** si se daña y no hay respaldo, se pierde el historial.
10. Los documentos legales son **borradores** hasta que un abogado los revise.

---

## 6. Plan de mejoras sugerido

Ordenado de lo más urgente a lo menos.

1. **Antes de la entrega:** servir el panel desde el programa y compilarlo en el instalador; pantalla
   para guardar la clave de Claude; camino seguro (con código de confirmación) para activar el modo
   real; actualizar la lista de pendientes.
2. **Con el piloto en Facebook:** confirmar y corregir los parámetros de Composio (P-23); verificar los
   límites de las redes (P-10) y la carpeta de campañas (P-14).
3. **Seguridad:** cerrar P-01 y P-02 (decodificar imágenes en un subproceso limitado y limitar FFmpeg);
   comprobar FFmpeg en el instalador (P-03); regla de firewall de salida para FFmpeg.
4. **Panel:** botones para activar campañas y agregar promociones; pantalla de propuestas de campaña
   por fecha comercial; lista de "vencidas por decidir"; pantalla de editores autorizados del documento
   maestro; pantalla de sugerencias de competencia (P-37); importar un respaldo de otro equipo y
   elegir la carpeta de destino; corregir el mínimo de la frase de paso (12).
5. **Calidad:** estabilizar la prueba de velocidad del filtro (P-34); prueba manual del programador real
   (P-06); verificación visual y de accesibilidad (P-36).
6. **Producto:** ligar precios y productos en el documento maestro (P-35); un acceso directo de
   escritorio para el lanzador; opcionalmente, acceso desde el celular (exigiría usuario, contraseña
   y cifrado de la conexión: una decisión nueva).
7. **Más adelante:** anuncios con el toolkit de TikTok Ads en Composio, y la API de WhatsApp solo si hay
   un caso de uso (implicaría actualizar la política de privacidad por datos de clientes).

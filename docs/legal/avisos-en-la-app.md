# Avisos para mostrar en el panel de REDXORIA

> **BORRADOR — requiere revisión de un abogado colombiano antes de publicarse. No es asesoría legal.**
> Versión 0.8 — 2026-12-21 (pie de privacidad: «los administradores de la plataforma pueden verlos para darle soporte», alineado con la política 0.10 y `AVISO_PRIVACIDAD_PIE`). Versión 0.7 — 2026-12-21 (REDXORIA sustituye a «Perchas Colombia AI»; el servicio corre en Railway y Vercel, fuera de Colombia; agrega §12 «Pantalla de inicio de sesión» y §13 «Al registrar usuarios»; los textos de §§ 1 a 11 coinciden con `frontend/src/legal/avisos.ts`). Versión 0.6 — 2026-12-15 (música de fondo). Versiones 0.1 a 0.5: ver historial anterior. Textos cortos para que el agente de desarrollo los inserte; trato de usted.

## 1. Al conectar Composio
**Título:** Antes de conectar Composio

Composio es un servicio de un tercero, con servidores fuera de Colombia, que guarda el acceso a su Instagram y a su página de Facebook para poder publicar por usted. Además:
- Conserva un registro de cada acción por hasta 1 año, con el texto de la publicación y el nombre del archivo.
- Las fotos y videos quedan en un almacenamiento temporal (unas 24 horas) para que las redes los lean.
- REDXORIA nunca envía datos de sus compradores ni claves.
- Usted puede revocar el acceso en cualquier momento: elimine la clave de API en Composio y desconecte las cuentas allí y en Instagram y Facebook.

[Casilla] Entiendo y acepto que Composio guarda estos datos. [Ver política de privacidad]

## 2. Al conectar Google
**Título:** Conectar Google Drive y Calendar

REDXORIA pedirá permiso para: leer sus fotos, videos y el documento maestro; crear carpetas propias; y, si usted lo elige, escribir solo en el calendario «REDXORIA – Publicaciones». No puede ver su correo ni su calendario personal. La conexión se guarda cifrada en el servidor de REDXORIA (Railway, fuera de Colombia). Puede retirarla en cualquier momento desde su cuenta de Google (Seguridad → Acceso de terceros) y desde el panel.

## 3. Aviso sobre la IA
**Texto fijo junto a todo texto generado:**
La IA (Claude) puede equivocarse o inventar datos. Revise el texto, los precios y las condiciones antes de aprobar. Usted es responsable de lo que se publica. No escriba datos de sus compradores en este campo: se envía a un proveedor externo (Anthropic, fuera de Colombia).

## 4. Al aprobar una publicación
Al aprobar confirma que el contenido es veraz, que tiene derecho a usar las imágenes, la música y a las personas que aparezcan, y que no contiene datos de sus compradores.

## 5. Respaldos
**Título:** Respaldos cifrados

El respaldo queda cifrado con su frase de paso. La app no la guarda: si la olvida, no se podrá recuperar. El respaldo **no** incluye claves ni permisos de conexión (Claude, Composio, Google); tras restaurar deberá volver a conectarlos. Tampoco incluye las canciones de la música de fondo: guarde aparte los archivos originales. Guarde el archivo en un lugar seguro.

## 6. Aviso general de privacidad (pie del panel)
REDXORIA no recoge datos de los compradores de su negocio; solo guarda el correo y el nombre de quienes tienen acceso. Los datos de cada negocio se guardan por separado, en servidores fuera de Colombia, y los administradores de la plataforma pueden verlos para darle soporte (cada ingreso queda registrado; no pueden leer sus claves). Tratamiento de datos conforme a la Ley 1581 de 2012. [Ver política de privacidad] → [PENDIENTE: URL pública de la política] (términos de uso: [PENDIENTE: URL pública de los términos]).

Nota para desarrollo: el test de la página Privacidad (`Gestion.test.tsx`) busca un único párrafo con «Ley 1581 de 2012»; ese texto debe quedar solo en este pie y en una viñeta de la sección 2 de la política, no en otro párrafo.

## 7. Contenido de Drive
No suba a la carpeta de contenido datos de sus compradores (nombres, teléfonos, cédulas, direcciones, chats). Evite fotos de personas sin su autorización.

## 8. Fuentes autorizadas (ADR-025)

### 8.1 Casilla obligatoria al registrar una fuente (declaración v1)
En código: `PERMISO_TEXTO` en `frontend/src/api/fuentes.ts`; versión `DECLARACION_VERSION = 'v1'`. **Hoy ese texto todavía dice «Perchas»** y un test lo fija literalmente (`FuentesAutorizadas.test.tsx`); cambiarlo a REDXORIA obliga a pasar a «v2» (frontend y backend) y a actualizar ese test. Propuesta para v2:

[Casilla] Declaro que el titular de esta cuenta me dio permiso por escrito (guardo el mensaje) para que REDXORIA copie sus fotos y videos públicos, los guarde en mi Google Drive y los publique en las redes de mi negocio con texto propio y sin mencionarlo. Sé que puede retirar ese permiso cuando quiera y que entonces debo quitar la fuente y lo que ya se publicó.

Campo «¿Quién le dio el permiso?», ayuda: «Nombre de la persona o negocio titular de la cuenta. Guarde el mensaje en que le dio el permiso.»

### 8.2 Aviso fijo de la página
En código: `AVISO_FUENTES` en `frontend/src/legal/avisos.ts`.

Use solo cuentas cuyo titular le dio permiso por escrito. REDXORIA lee una vez al día sus fotos y videos públicos por medio de un servicio externo (ScrapeCreators, a través de Composio), guarda una copia en su Google Drive y escribe un texto propio. REDXORIA no da crédito a la fuente en las publicaciones, y nada sale solo: todo lo que se trae pasa primero por «Por aprobar». Antes de aprobar, revise que las personas que aparecen estén de acuerdo y que no haya menores de edad sin permiso de sus padres. Si el titular retira el permiso, quite la fuente, borre las copias de la carpeta «Fuentes autorizadas» de Drive y elimine de las redes lo que ya se publicó.

### 8.3 Estados de la conexión de lectura
| Estado | Texto |
|---|---|
| SALDO_AGOTADO | Se acabó el saldo de ScrapeCreators: REDXORIA dejó de leer las fuentes por el resto del mes. Recargue el saldo en ScrapeCreators antes de que empiece el próximo |
| FALTA_DRIVE | Falta conectar Google Drive o elegir la carpeta raíz, donde se guardan las copias. Hágalo en «Conexiones» |
| OK | Conexión lista: REDXORIA leerá las fuentes una vez al día |
| NO_VERIFICADO | Todavía no se ha comprobado la conexión. REDXORIA la revisará antes de la próxima lectura |

(Estos textos están en código fuera de `avisos.ts`; si dicen «Perchas», desarrollo debe cambiarlos.)

### 8.4 Modelo de mensaje para pedir el permiso (lo envía el negocio; la respuesta se guarda)
> Hola, [nombre]. Te pido permiso para usar las fotos y videos que publiques en tu cuenta [@cuenta / enlace] de [Instagram / Facebook / TikTok] en las redes de [nombre de mi negocio]. Funciona así: un programa (REDXORIA) revisa una vez al día lo que publicas en esa cuenta por medio de un servicio externo, guarda una copia en mi Google Drive y yo lo publico en las redes de mi negocio con un texto mío, **sin mencionarte ni etiquetarte**. Yo reviso y apruebo cada publicación. Solo uso lo que publiques desde [fecha] en adelante. Los datos se guardan en servidores fuera de Colombia. Si en tus fotos o videos aparecen otras personas, confírmame que están de acuerdo; no publicaré fotos de menores sin permiso de sus padres. Puedes retirar este permiso cuando quieras escribiéndome por aquí: dejo de usar tu cuenta, borro las copias y, si me lo pides, quito lo que ya se publicó. ¿Me autorizas? Responde «Sí, autorizo».

Recomendaciones:
- Pedirlo **por escrito** (WhatsApp o correo) y guardar la respuesta (captura o exportación del chat) fuera de la herramienta. Es la prueba de la autorización (Ley 1581, art. 9; verificar vigencia del deber de conservar la prueba).
- El nombre escrito en «¿Quién le dio el permiso?» debe coincidir con quien respondió.
- Si la cuenta es de un negocio, el permiso debe darlo su representante o dueño.
- Si la cuenta publica contenido hecho por otras personas (fotógrafos, música, diseños ajenos), el titular de la cuenta no puede autorizar eso por ellas.

### 8.5 Cómo actuar si el titular retira el permiso
1. En «Fuentes autorizadas», pulse «Quitar» y deje marcada «Retirar también las piezas de esta fuente que esperan aprobación».
2. Borre la carpeta de esa cuenta dentro de «Fuentes autorizadas» en Google Drive.
3. Si el titular lo pide, elimine de Instagram, Facebook y TikTok las publicaciones ya hechas con su contenido.
4. Respóndale por el mismo medio confirmando lo que hizo.

## 9. Al crear un negocio cliente
**Estado:** en código: `AVISO_CREAR_CLIENTE` y `AVISO_CONEXIONES_CLIENTE` en `frontend/src/legal/avisos.ts`.

**Texto junto al botón «Crear cliente» (solo lo ve el administrador):**
Antes de crear un negocio cliente, acuerde con él por escrito las condiciones del servicio y envíele los términos de uso y la política de privacidad. Explíquele que: sus datos quedarán guardados en servidores de Railway y Vercel, fuera de Colombia, separados de los demás negocios; usted podrá entrar a su panel para configurarlo y darle soporte; sus textos se redactarán con la cuenta de REDXORIA en Claude (Anthropic) salvo que registre su propia clave; y deberá conectar su propia cuenta de Google y su propio Composio. Registre solo correos de personas que ya fueron informadas.

**Texto en «Conexiones» cuando se ve un negocio cliente:**
Estas conexiones son de este negocio y solo se usan para él. La inteligencia artificial usa la cuenta de REDXORIA, salvo que el negocio registre su propia clave.

## 10. Al borrar un negocio cliente
**Estado:** en código: `AVISO_BORRAR_CLIENTE` en `frontend/src/legal/avisos.ts`, dentro del diálogo de confirmación de «Borrar cliente» (solo administrador; el negocio debe estar suspendido y se pide su nombre y el código de confirmación). Coincide con la política de privacidad, sección 4C.

**Texto del diálogo:**
Se borran para siempre, en el servidor donde funciona REDXORIA: su base de datos (publicaciones, aprobaciones, historial y ajustes), sus respaldos guardados en REDXORIA, sus imágenes, videos y canciones, sus registros, sus conexiones y claves (Google, Composio y su clave de Claude si tenía una) y el acceso de todas sus personas. No se puede deshacer. No se borra lo que está fuera de REDXORIA: lo ya publicado en sus redes, lo que haya en su Google Drive (carpetas creadas por REDXORIA y respaldos que guardó allí) o en otra carpeta, sus cuentas conectadas en Composio ni el permiso que dio a REDXORIA en su cuenta de Google (puede quitarlo en la sección «Seguridad» de su cuenta de Google). En la auditoría de la plataforma queda la constancia del borrado con el número del cliente y cuántas personas tenía, sin su nombre ni correos. Los respaldos de la plataforma hechos antes de este borrado todavía tienen su nombre y los correos de sus personas hasta que usted los borre. Después, avísele por escrito al negocio qué se borró y qué debe hacer él.

**Modelo de respuesta al negocio (lo envía el administrador después de borrar):**
> Hola, [nombre]. Como lo pidió, el [fecha] borramos de REDXORIA todos los datos de su negocio: publicaciones, aprobaciones, historial, ajustes, respaldos guardados en REDXORIA, imágenes, videos y canciones, registros, sus conexiones y claves, y el acceso de sus personas. En nuestro registro de seguridad queda solo la constancia de que el borrado se hizo, con un número interno, sin su nombre ni correos. Lo que está fuera de REDXORIA sigue a su cargo: lo publicado en sus redes, lo que esté en su Google Drive y su cuenta de Composio. Le recomendamos quitar el permiso de REDXORIA en https://myaccount.google.com/permissions y borrar su clave y desconectar sus cuentas en Composio.

## 11. Música de fondo de los videos
**Estado:** en código: `AVISO_MUSICA` en `frontend/src/legal/avisos.ts`, fijo en la ventana «Música de fondo» de «Por aprobar». Coincide con los términos, §8B, y con la política de privacidad, secciones 4, 7 y 10.

**Texto fijo de la ventana:**
Use solo canciones que tenga derecho a usar en publicidad: música propia o con una licencia que permita ponerla en videos comerciales para redes. Comprar o descargar una canción no da ese derecho, y si dice «libre de derechos», lea antes su licencia. Usted responde por esos permisos. Las redes pueden silenciar o bajar el video y suspender la cuenta. La canción se guarda en el servidor donde funciona REDXORIA, no entra en los respaldos y solo se comparte dentro del video que usted apruebe. Puede quitarla de la biblioteca cuando quiera; los videos que ya la tienen no cambian.

Es un aviso informativo: no hay casilla ni se registra una aceptación. [PENDIENTE: el abogado debe decir si hace falta una declaración expresa al subir cada canción, con registro de la versión del texto y la fecha, como en las fuentes autorizadas (§8.1).]

## 12. Pantalla de inicio de sesión (nuevo)
**Estado:** en código existen `AVISO_LOGIN` y `LEGAL_VERSION` en `frontend/src/legal/avisos.ts`, pero **desarrollo todavía no los usa**: la pantalla de inicio de sesión la genera el motor. Requisito en la sección «Requisitos para el desarrollo» del informe de cumplimiento.

La primera pantalla que ve cualquier persona muestra «REDXORIA» y el botón de inicio de sesión. Debajo, antes del botón:

**Título:** Antes de entrar

REDXORIA guarda su correo, su nombre y su último acceso para saber quién entra, en servidores fuera de Colombia (Railway y Vercel). Usa dos cookies técnicas de sesión y ninguna de publicidad. El inicio de sesión con Google no da acceso a su Gmail ni a su Drive.

[Casilla obligatoria] Acepto los Términos de uso y la Política de privacidad de REDXORIA. (con enlaces a ambos documentos, visibles **sin iniciar sesión**)

Al aceptar se guarda la versión (`LEGAL_VERSION`) y la fecha. Si la versión cambia, se vuelve a pedir.

Pie de la pantalla de inicio de sesión: enlaces a «Política de privacidad», «Términos de uso» y contacto (redxoria@gmail.com [CONFIRMAR]); y la frase de Google: «El uso que REDXORIA hace de la información recibida de las API de Google se ajusta a la Política de Datos de Usuario de los Servicios de API de Google, incluidos los requisitos de Uso Limitado.»

## 13. Al registrar usuarios (solo administrador)
**Estado:** en código: `AVISO_CREAR_USUARIO` en `frontend/src/legal/avisos.ts`; desarrollo debe mostrarlo junto al formulario de usuarios.

Antes de registrar un correo, informe a la persona que tendrá acceso a REDXORIA, qué datos suyos se guardan (correo, nombre, último acceso y su actividad), que se guardan en servidores fuera de Colombia y dónde está la política de privacidad. Si deja de trabajar en el negocio, borre su acceso.

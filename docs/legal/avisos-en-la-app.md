# Avisos para mostrar en el panel

> **BORRADOR — requiere revisión de un abogado colombiano antes de publicarse.**
> Versión 0.4 — 2026-12-14 (modo servidor, Etapa 3: §2 y §9 dicen «el equipo o servidor donde funciona Perchas» en lugar de «este computador», válido en ambos modos). Versión 0.3 — 2026-12-14 (multicliente: «datos de clientes» pasa a «datos de sus compradores» en §§ 1, 3 y 7 para no confundir con los negocios clientes; §6 informa la separación por negocio y el acceso del administrador; agrega §9 «Al crear un negocio cliente»). Versión 0.2 — 2026-12-01 (agrega §8 «Fuentes autorizadas»). Textos cortos para que el agente de desarrollo los inserte; trato de usted.

## 1. Al conectar Composio
**Título:** Antes de conectar Composio

Composio es un servicio de un tercero, con servidores fuera de Colombia, que guarda el acceso a su Instagram y a su página de Facebook para poder publicar por usted. Además:
- Conserva un registro de cada acción por hasta 1 año, con el texto de la publicación y el nombre del archivo.
- Las fotos y videos quedan en un almacenamiento temporal (unas 24 horas) para que las redes los lean.
- Perchas nunca envía datos de sus compradores ni claves.
- Usted puede revocar el acceso en cualquier momento: elimine la clave de API en Composio y desconecte las cuentas allí y en Instagram y Facebook.

[Casilla] Entiendo y acepto que Composio guarda estos datos. [Ver política de privacidad]

## 2. Al conectar Google
**Título:** Conectar Google Drive y Calendar

Perchas pedirá permiso para: leer sus fotos, videos y el documento maestro; crear carpetas propias; y, si usted lo elige, escribir solo en el calendario «Perchas – Publicaciones». No puede ver su correo ni su calendario personal. La conexión se guarda cifrada en el equipo o servidor donde funciona Perchas. Puede retirarla en cualquier momento desde su cuenta de Google (Seguridad → Acceso de terceros) y desde el panel.

## 3. Aviso sobre la IA
**Texto fijo junto a todo texto generado:**
La IA (Claude) puede equivocarse o inventar datos. Revise el texto, los precios y las condiciones antes de aprobar. Usted es responsable de lo que se publica. No escriba datos de sus compradores en este campo: se envía a un proveedor externo (Anthropic).

## 4. Al aprobar una publicación
Al aprobar confirma que el contenido es veraz, que tiene derecho a usar las imágenes, la música y a las personas que aparezcan, y que no contiene datos de sus compradores.

## 5. Respaldos
**Título:** Respaldos cifrados

El respaldo queda cifrado con su frase de paso. La app no la guarda: si la olvida, no se podrá recuperar. El respaldo **no** incluye claves ni permisos de conexión (Claude, Composio, Google); tras restaurar deberá volver a conectarlos. Guarde el archivo en un lugar seguro.

## 6. Aviso general de privacidad (pie del panel)
Perchas no recoge datos de los compradores de su negocio; solo guarda el correo y el nombre de quienes tienen acceso. Los datos de cada negocio se guardan por separado y el administrador de la plataforma puede verlos. Tratamiento de datos conforme a la Ley 1581 de 2012. [Ver política de privacidad] → https://charlieviloria98.github.io/perchas-colombia-legal/privacidad.html (condiciones de uso: https://charlieviloria98.github.io/perchas-colombia-legal/terminos.html)

## 7. Contenido de Drive
No suba a la carpeta de contenido datos de sus compradores (nombres, teléfonos, cédulas, direcciones, chats). Evite fotos de personas sin su autorización.

## 8. Fuentes autorizadas (ADR-025)

### 8.1 Casilla obligatoria al registrar una fuente (declaración v1)
En código: `PERMISO_TEXTO` en `frontend/src/api/fuentes.ts`; versión `DECLARACION_VERSION = 'v1'`.

[Casilla] Declaro que el titular de esta cuenta me dio permiso por escrito (guardo el mensaje) para que Perchas copie sus fotos y videos públicos, los guarde en mi Google Drive y los publique en las redes de Perchas con texto propio y sin mencionarlo. Sé que puede retirar ese permiso cuando quiera y que entonces debo quitar la fuente y lo que ya se publicó.

Se mantiene «v1» porque el texto se fijó antes de registrar fuentes reales. Si se cambia después de que exista alguna fuente, hay que pasar a «v2» (frontend y backend) para saber qué texto aceptó el dueño en cada alta.

Campo «¿Quién le dio el permiso?», ayuda: «Nombre de la persona o negocio titular de la cuenta. Guarde el mensaje en que le dio el permiso.»

### 8.2 Aviso fijo de la página
En código: `AVISO_FUENTES` en `frontend/src/legal/avisos.ts`.

Use solo cuentas cuyo titular le dio permiso por escrito. Perchas lee una vez al día sus fotos y videos públicos por medio de un servicio externo (ScrapeCreators, a través de Composio), guarda una copia en su Google Drive y escribe un texto propio. Perchas no da crédito a la fuente en las publicaciones, y nada sale solo: todo lo que se trae pasa primero por «Por aprobar». Antes de aprobar, revise que las personas que aparecen estén de acuerdo y que no haya menores de edad sin permiso de sus padres. Si el titular retira el permiso, quite la fuente, borre las copias de la carpeta «Fuentes autorizadas» de Drive y elimine de las redes lo que ya se publicó.

### 8.3 Estados de la conexión de lectura
| Estado | Texto |
|---|---|
| SALDO_AGOTADO | Se acabó el saldo de ScrapeCreators: Perchas dejó de leer las fuentes por el resto del mes. Recargue el saldo en ScrapeCreators antes de que empiece el próximo |
| FALTA_DRIVE | Falta conectar Google Drive o elegir la carpeta raíz, donde se guardan las copias. Hágalo en «Conexiones» |
| OK | Conexión lista: Perchas leerá las fuentes una vez al día |
| NO_VERIFICADO | Todavía no se ha comprobado la conexión. Perchas la revisará antes de la próxima lectura |

### 8.4 Modelo de mensaje para pedir el permiso (lo envía el dueño; la respuesta se guarda)
> Hola, [nombre]. Te pido permiso para usar las fotos y videos que publiques en tu cuenta [@cuenta / enlace] de [Instagram / Facebook / TikTok] en las redes de Perchas Colombia. Funciona así: un programa revisa una vez al día lo que publicas en esa cuenta por medio de un servicio externo, guarda una copia en mi Google Drive y yo lo publico en las redes de Perchas con un texto mío, **sin mencionarte ni etiquetarte**. Yo reviso y apruebo cada publicación. Solo uso lo que publiques desde [fecha] en adelante. Si en tus fotos o videos aparecen otras personas, confírmame que están de acuerdo; no publicaré fotos de menores sin permiso de sus padres. Puedes retirar este permiso cuando quieras escribiéndome por aquí: dejo de usar tu cuenta, borro las copias y, si me lo pides, quito lo que ya se publicó. ¿Me autorizas? Responde «Sí, autorizo».

Recomendaciones:
- Pedirlo **por escrito** (WhatsApp o correo) y guardar la respuesta (captura o exportación del chat) fuera de la herramienta, en un lugar seguro. Es la prueba de la autorización (Ley 1581, art. 9; verificar vigencia del deber de conservar la prueba).
- El nombre escrito en «¿Quién le dio el permiso?» debe coincidir con quien respondió.
- Si la cuenta es de un negocio, el permiso debe darlo su representante o dueño.
- Si la cuenta publica contenido hecho por otras personas (fotógrafos, música, diseños ajenos), el titular de la cuenta no puede autorizar eso por ellas.

### 8.5 Cómo actuar si el titular retira el permiso
1. En «Fuentes autorizadas», pulse «Quitar» y deje marcada «Retirar también las piezas de esta fuente que esperan aprobación».
2. Borre la carpeta de esa cuenta dentro de «Fuentes autorizadas» en Google Drive.
3. Si el titular lo pide, elimine de Instagram, Facebook y TikTok las publicaciones ya hechas con su contenido.
4. Respóndale por el mismo medio confirmando lo que hizo.

## 9. Al crear un negocio cliente (multicliente, Etapa 2)
**Estado:** propuesta; aún no está en `avisos.ts` ni en la pantalla Clientes. Requisito para el agente de desarrollo (pasa por `preservador` y `security-auditor`).

**Texto junto al botón «Crear cliente» (solo lo ve el administrador):**
Antes de crear un negocio cliente, acuerde con él por escrito las condiciones del servicio y envíele la política de privacidad. Explíquele que: sus datos quedarán guardados en el equipo o servidor donde funciona Perchas (si es un servidor de hosting, probablemente fuera de Colombia), separados de los demás; usted podrá entrar a su panel; sus textos se redactarán con la cuenta de Perchas en Claude (Anthropic) salvo que registre su propia clave; y deberá conectar su propia cuenta de Google y su propio Composio. Registre solo correos de personas que ya fueron informadas.

**Texto en «Conexiones» cuando se ve un negocio cliente (lo ven el negocio y el administrador):**
Estas conexiones son de este negocio y solo se usan para él. La inteligencia artificial usa la cuenta de Perchas, salvo que el negocio registre su propia clave.

[PENDIENTE desarrollo, relacionado: opción para borrar un negocio cliente con todos sus datos, respaldos y credenciales (hoy solo se puede suspender).]

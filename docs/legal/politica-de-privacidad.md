# Política de tratamiento de datos personales — REDXORIA

> **BORRADOR — requiere revisión de un abogado colombiano antes de publicarse. No es asesoría legal.**
> **Última actualización: 21 de diciembre de 2026.**
> Versión 0.10 (borrador) — 2026-12-21. Cambios frente a la 0.9: se aclara que hay un **superadministrador** y puede haber otros **administradores** de la plataforma (ya no «administrador único»); qué ven y hacen sobre cada negocio y que no pueden leer las claves; quién guarda el ID y el secreto del cliente OAuth de Google (la plataforma, no cada negocio); el **acceso de emergencia** y su registro; y el modo «Viendo como».
> Versión 0.9 (borrador) — 2026-12-21. Cambios frente a la 0.8: el software pasa de llamarse «Perchas Colombia AI» a **REDXORIA**; se publica en la web (panel en Vercel, motor y datos en Railway, fuera de Colombia); un administrador único crea negocios clientes y cada negocio tiene usuarios que entran con Google; se agregan encargados de tratamiento y transferencia internacional (Vercel, Railway, Google, Anthropic, Composio, ScrapeCreators, Meta), roles, cookies, conservación, borrado de un negocio y derechos del titular. Versiones anteriores: 0.8 (2026-12-15) a 0.1 (2026-11-26), cuando el software era de uso interno de un solo negocio.
> Toda referencia normativa lleva «verificar vigencia»: no se pudo consultar la fuente oficial al redactar.
>
> **Versión pública:** [PENDIENTE: URL pública definitiva, por ejemplo la dirección del panel más `/privacidad`, sin necesidad de iniciar sesión]. La versión pública anterior (1.0, de diciembre de 2026) hablaba de «Perchas Colombia» y de un uso solo en el computador del propietario; **debe reemplazarse por esta versión antes de dar acceso a otras personas**. Todo cambio de fondo en este borrador debe reflejarse también en la página pública (nueva versión y fecha) para que no se contradigan.

## 1. Responsable del tratamiento

| Campo | Dato |
|---|---|
| Nombre comercial | REDXORIA |
| Razón social / nombre completo del titular | [PENDIENTE: razón social o nombre completo] |
| NIT / documento | [PENDIENTE: NIT] |
| Dirección | [PENDIENTE: dirección física y ciudad] |
| País | [PENDIENTE: confirmar que el responsable está en Colombia; si no, revisar con el abogado qué ley aplica] |
| Correo para consultas, reclamos y solicitudes de datos | redxoria@gmail.com [CONFIRMAR con el dueño que este correo se publique como contacto] |
| Teléfono | [PENDIENTE: opcional] |
| Persona o área que atiende solicitudes | [PENDIENTE: nombre o cargo] |

**Dos papeles distintos.** Para entender esta política conviene separar:
- **Datos de las cuentas de acceso** (quién entra a REDXORIA): REDXORIA decide para qué se usan y es su **responsable**.
- **Datos que cada negocio cliente guarda en REDXORIA** (su contenido, sus redes, las personas que aparecen en sus fotos, sus fuentes autorizadas, sus canciones): el **responsable es el negocio cliente** y REDXORIA los trata **por encargo del negocio**, solo para prestarle el servicio (sección 4C). [PENDIENTE: el abogado debe confirmar esta distinción responsable/encargado y redactar el contrato o condiciones con cada negocio; Ley 1581, arts. 17 y 18, y Decreto 1377 de 2013 compilado en el Decreto 1074 de 2015, verificar vigencia.]

## 2. Marco legal (verificar vigencia de cada norma)

- Constitución Política de Colombia, artículo 15 (intimidad y hábeas data).
- Ley 1581 de 2012 (régimen general de protección de datos personales).
- Decreto 1377 de 2013, hoy compilado en el Decreto 1074 de 2015 (reglamentación parcial).
- Circular Única de la Superintendencia de Industria y Comercio (SIC), título V (incluye la transferencia internacional de datos y la lista de países con nivel adecuado).
- Decreto 090 de 2018 y normas sobre el Registro Nacional de Bases de Datos (RNBD).
- Ley 23 de 1982 y Decisión Andina 351 de 1993 (derechos de autor), en lo que toca al contenido de terceros que se republica y a la música de fondo de los videos.
- Si una persona usuaria o titular está fuera de Colombia, pueden aplicar también las leyes de su país. [PENDIENTE: el abogado debe decir si hay que cubrir otras jurisdicciones.]

## 3. Qué es REDXORIA y qué cubre esta política

**REDXORIA** es un software por Internet que ayuda a negocios a preparar, aprobar y publicar contenido en redes sociales y a medir resultados, con apoyo de inteligencia artificial. **No es un sitio abierto al público**: nadie puede registrarse solo. El **superadministrador** de la plataforma (hoy, el titular de redxoria@gmail.com) y los otros **administradores** que él autorice (la pantalla «Negocios» permite agregarlos y quitarlos, con código de confirmación) crean **negocios clientes** y registran los correos de las personas de cada negocio que pueden entrar con su cuenta de Google.

**Por diseño, REDXORIA no recoge datos de los compradores de los negocios**: no tiene formularios para compradores, no guarda teléfonos, cédulas, direcciones ni historiales de compra, y no recibe mensajes de compradores. Los negocios tienen prohibido subir esos datos.

**Roles de las personas dentro de REDXORIA:**

| Rol | Qué puede hacer | Qué datos suyos se tratan |
|---|---|---|
| Administrador de la plataforma (el superadministrador y los demás administradores que él agregue) | Crear, suspender y borrar negocios clientes; registrar y borrar usuarios; entrar al panel de cada negocio («Viendo como») para configurar, dar soporte y supervisar. Solo el superadministrador guarda o cambia el ID y el secreto de Google de la plataforma | Correo, nombre, identificador de Google, último acceso y su actividad en el registro de auditoría |
| Usuario de un negocio cliente | Ver y manejar solo la información de su negocio, según lo que su negocio le permita | Correo, nombre, negocio, identificador de Google, último acceso y su actividad en el registro de auditoría |

Además, con la función **«Fuentes autorizadas»**, el software trata algunos datos de **terceros que no son usuarios**: personas o negocios que autorizaron a un negocio cliente a usar las fotos y videos públicos de sus cuentas de Instagram, Facebook o TikTok (secciones 4, 6, 8 y 10).

## 4. Datos que se tratan

En esta tabla y en las secciones 4A, 5 y 7, cuando se habla del «negocio», de «su Drive» o de «sus redes», se refiere a cada negocio cliente respecto de sus propios datos, su propia cuenta de Google y su propia cuenta de Composio (sección 4C).

**Dónde quedan los datos.** Todo lo que sigue se guarda en el **motor de REDXORIA, alojado en Railway** (disco del servicio, carpeta `/data`), y el panel que ve el usuario se sirve por **Vercel**. Ambos proveedores están **fuera de Colombia** (sección 7). [PENDIENTE: región exacta del servicio y del volumen en Railway.]

| Dato | De quién | Dónde queda | Para qué |
|---|---|---|---|
| **Cuentas de acceso**: correo autorizado, nombre (opcional, escrito por el administrador o, si no, el que entrega Google), rol, negocio al que pertenece, si el acceso está activo, identificador de la cuenta de Google (`sub`) y fecha y hora del último acceso | Administrador y usuarios de los negocios clientes | Base de datos del motor (Railway) | Permitir la entrada solo a personas autorizadas, mostrar a cada una solo lo de su negocio y proteger la cuenta (sección 4B) |
| Registro de inicios de sesión (entradas aceptadas y rechazadas, con fecha, rol y motivo del rechazo; puede incluir la dirección IP que reenvía Vercel) | Usuarios | Registro de auditoría, con números internos de usuario, **sin correos** | Seguridad y control de accesos |
| **Conexión con Drive y Calendar de Google**: permisos concedidos, el acceso (token) y el identificador interno de la cuenta (`permissionId`). En esta conexión **no se pide el correo ni el perfil** de la cuenta | Negocio | Token cifrado en el archivo de secretos del negocio (Railway); identificador en la base del negocio | Leer fotos y videos de la carpeta de contenido, crear carpetas propias y sincronizar un calendario de publicaciones |
| Documento maestro (Google Docs elegido por el negocio): texto exportado, versiones, y **nombre y correo de la última persona que lo modificó y correos de quienes tienen permiso de edición** | Negocio y personas a las que compartió el documento | Base de datos del negocio | Usar solo precios y promociones aprobados y avisar si alguien cambió el documento o sus permisos. Esos nombres y correos no se envían a la IA ni a otros proveedores |
| Acceso a cuentas de Instagram y Facebook del negocio (guardado en Composio) y su clave de API de Composio | Negocio | Clave: archivo de secretos cifrado; acceso a redes: nube de Composio | Publicar contenido aprobado |
| Contenido del negocio: fotos, videos, textos, precios, promociones, nombres de categorías | Negocio y personas que aparezcan en las imágenes | Google Drive del negocio y base de datos del negocio | Preparar y publicar publicaciones |
| **Canciones para la música de fondo** (MP3 o M4A que sube el usuario): el audio, sin la carátula ni los datos internos del archivo; el nombre del archivo; formato, duración, tamaño y fecha. La voz o el nombre de un artista pueden ser datos personales | Negocio; autores, intérpretes o personas que se oigan | Carpeta de datos del negocio (Railway). El nombre de la canción elegida queda en la base junto a la publicación. La auditoría guarda solo su identificador | Poner música de fondo a los videos. El negocio responde por tener los derechos (Términos de uso, §8B) |
| Métricas agregadas de las redes (alcance, interacciones, clics, reproducciones) | Audiencia, solo como cifras agregadas, sin identificar personas | Base de datos del negocio | Informes y recomendaciones |
| Registro de auditoría (quién aprobó qué y cuándo; altas, bajas y suspensiones de usuarios y negocios) | Usuarios | Base de la plataforma o del negocio, con números internos | Control y seguridad |
| Nombres y enlaces públicos de competidores, escritos por el negocio | Terceros (negocios) | Base de datos del negocio | Análisis interno. El software no abre esos enlaces |
| Fuentes autorizadas: nombre de la cuenta o enlace de la página, nombre de quien dio el permiso, fecha de confirmación y versión de la declaración aceptada | Titulares de las cuentas que dieron permiso | Base del negocio y auditoría; el nombre de la cuenta aparece en el nombre de una carpeta de Drive | Leer el contenido autorizado y poder demostrar la autorización |
| Fotos y videos públicos de esas cuentas (pueden mostrar personas) y el texto original de cada publicación | Titulares de las cuentas y personas que aparezcan | Copia adaptada, sin ubicación ni metadatos, en el Drive del negocio; copias temporales en Railway; el texto original solo en la base y por poco tiempo (sección 10) | Republicar en las redes del negocio, con texto propio, solo con su aprobación |
| Respaldos cifrados (base de datos de un negocio o de la plataforma) | Los mismos titulares de los datos que contienen | Disco del motor (Railway) o donde el administrador los guarde | Recuperar datos ante un fallo |

**Datos que NO se recogen:** datos de los compradores de los negocios, datos sensibles (salud, origen, biometría, etc.), datos de pago, ubicación, contactos del teléfono, contraseñas (no existen: se entra con Google) ni la foto de perfil de Google. No se usan cookies de publicidad ni de analítica. El software no busca datos de menores; si una foto o video de una fuente autorizada muestra a un menor, no debe aprobarse sin autorización de sus representantes legales. Si algún día se recogieran datos de compradores (por ejemplo, un formulario o mensajes de WhatsApp Business), esta política debe actualizarse **antes** de empezar.

**Aviso sobre imágenes de personas:** si una foto o video muestra a una persona identificable (modelo, empleado, cliente con su dotación), la imagen es un dato personal. El negocio solo debe usar imágenes con autorización escrita de la persona (y, si es menor de edad, de sus representantes legales). Ver los Términos de uso.

## 4A. Uso de datos de Google (Uso Limitado)

Esta sección debe mantenerse igual en el fondo que la política publicada y que lo declarado en la pantalla de consentimiento de Google Cloud.

**Alcances que pide el código** (`backend/app/integrations/google/constants.py` y `backend/app/auth/google_login.py`; lista blanca, nunca `drive` ni `calendar` completos):

| Alcance | Se pide | Qué permite | Uso |
|---|---|---|---|
| `drive.readonly` (restringido) | Siempre, al conectar Drive | Leer archivos y metadatos de Drive, miniaturas, exportar el documento maestro y ver sus permisos y último modificador | Mostrar y preparar el contenido; leer precios y promociones aprobados; alertar cambios de acceso. No modifica ni borra archivos |
| `drive.file` | Siempre, al conectar Drive | Solo archivos y carpetas creados por REDXORIA | Carpetas de campaña, paquetes para publicar a mano y carpeta «Fuentes autorizadas» con sus copias |
| `calendar.app.created` | Opcional, al conectar Calendar | Solo calendarios creados por REDXORIA | Calendario «REDXORIA – Publicaciones»; no lee ni cambia otros calendarios |
| `openid`, `email`, `profile` | Solo al **iniciar sesión** (sección 4B) | Saber qué cuenta de Google entra: su identificador, su correo (y si Google lo verificó) y su nombre | Comprobar que el correo está en la lista de autorizados. No da acceso a Gmail, Drive, Calendar ni archivos. No se guarda la foto de perfil |

El inicio de sesión y la conexión con Drive y Calendar son **pasos separados**: iniciar sesión no da acceso a Drive ni a Calendar, y la conexión con Drive no pide el correo ni el perfil.

**Qué datos de Google salen del motor:**
- **A Anthropic (Claude):** solo texto: precios, promociones, condiciones, afirmaciones aprobadas, materiales, teléfonos y dominios oficiales tomados de la versión **aprobada** del documento maestro, más el nombre de la categoría. No se envían fotos, videos ni archivos de Drive, ni nombres o correos de editores, ni datos de las cuentas de acceso. Antes del envío se eliminan teléfonos y contactos no oficiales.
- **A Composio y Meta:** al aprobar una publicación, la foto o video elegido de Drive y el texto aprobado, para publicar en Instagram o Facebook. Nunca datos de las cuentas de acceso.
- **A Google:** lo que se crea queda en la cuenta de Google del negocio. Al iniciar sesión, Google sabe que la persona entró a REDXORIA.
- **A Vercel y Railway:** todo pasa por ellos como proveedores de infraestructura (sección 7), no para uso propio de ellos.

**Compromisos (Uso Limitado):** los datos de Google no se venden ni se ceden; no se usan para publicidad, perfiles ni anuncios personalizados; no se usan para entrenar, mejorar ni ajustar modelos de IA generalizados ni se permite ese uso; solo los ven el negocio, el administrador de la plataforma (para soporte, sección 4C) y quienes ellos autoricen, o cuando lo exijan la seguridad o la ley; solo se usan para las funciones descritas.

Frase obligatoria: «El uso que REDXORIA hace de la información recibida de las API de Google se ajusta a la Política de Datos de Usuario de los Servicios de API de Google, incluidos los requisitos de Uso Limitado.» (https://developers.google.com/terms/api-services-user-data-policy).

**Revocar el acceso:** desde REDXORIA (desconectar Google revoca el token ante Google y lo borra de los secretos) o en https://myaccount.google.com/permissions. Al desconectar, el código **no** borra el índice de Drive, las miniaturas, las versiones del documento maestro ni los correos de editores; las carpetas, copias y el calendario creados siguen en la cuenta de Google. Se pueden borrar a pedido por correo. [PENDIENTE desarrollo: opción «borrar también los datos de Google guardados» al desconectar.] Quitar el permiso de inicio de sesión en Google no borra la cuenta de acceso en REDXORIA; para eso, vea la sección 4B.

[PENDIENTE: confirmar que las condiciones comerciales vigentes de Anthropic, Composio, Vercel y Railway respaldan el compromiso de no entrenar modelos con estos datos (verificar vigencia).]

## 4B. Cuentas de acceso, inicio de sesión con Google y cookies

**Quién puede entrar.** Solo las personas cuyo correo registró el administrador de la plataforma. El administrador registra cada correo, le asigna un rol y, si es usuario de un negocio, el negocio al que pertenece. No hay registro libre ni contraseñas: la persona pulsa «Continuar con Google» y entra con su cuenta de Google. El superadministrador se identifica con redxoria@gmail.com y puede registrar a otros administradores de la plataforma; hay además un acceso de emergencia (sección 4C).

**Qué recibe REDXORIA de Google al iniciar sesión.** Google entrega un comprobante de identidad con: un identificador de la cuenta (`sub`), el correo, si Google verificó ese correo y el nombre. REDXORIA **no** accede a Gmail, Drive, Calendar, contactos ni archivos en este paso. El comprobante se revisa en memoria y **no se guarda**; los permisos que Google entrega en el inicio de sesión se descartan.

**Qué se guarda:**
- Correo autorizado, nombre (opcional), rol, negocio y si el acceso está activo. Los escribe el administrador.
- El identificador de la cuenta de Google (`sub`), que se guarda la primera vez que la persona entra. Sirve para que, si ese correo pasa a otra cuenta de Google, la otra cuenta no pueda entrar.
- El nombre que entrega Google, solo si el administrador no escribió uno.
- Fecha y hora del último acceso.
- En el registro de auditoría: cada entrada aceptada o rechazada, con fecha, número interno del usuario, rol, motivo del rechazo y, posiblemente, la IP desde donde se entró. **No se guarda el correo** en ese registro. Si alguien con un correo no autorizado intenta entrar, no se guarda su correo.

**Cookies.** REDXORIA usa solo dos cookies técnicas, necesarias para funcionar, y ninguna de publicidad, analítica ni de terceros. Se guardan en el dominio donde se abre el panel (Vercel):
- `perchas_login` (nombre técnico interno, heredado): dura como máximo 10 minutos; protege el paso por Google para que nadie haga entrar a otra persona con una cuenta ajena.
- `perchas_session` (nombre técnico interno, heredado): mantiene abierta la sesión. Se cierra sola tras 8 horas sin uso o 24 horas en total, o al pulsar «Cerrar sesión». No es legible por programas de la página (`HttpOnly`), solo viaja por HTTPS (`Secure`) y no se envía desde otros sitios (`SameSite=Strict`).

Como son estrictamente necesarias, no se pide una casilla aparte para ellas, pero se informan aquí y en la pantalla de inicio de sesión. [PENDIENTE: si se activan analíticas de Vercel u otras herramientas, o se cambian los nombres de las cookies, actualizar esta sección y pedir autorización.]

**Finalidad.** Permitir la entrada solo a personas autorizadas, mostrar a cada persona solo la información de su negocio, y llevar un registro de seguridad de quién entró y cuándo. Estos datos no se usan para publicidad, perfiles ni contacto comercial, y no se envían a la IA, a Composio ni a otros proveedores (salvo los de infraestructura de la sección 7).

**Quién los ve.** El administrador ve la lista de usuarios (correo, nombre, rol, negocio, estado y último acceso). Los usuarios de un negocio no ven los usuarios de otros negocios.

**Base de legitimación.** Ver sección 6.

**Conservación y borrado.** Los datos de la cuenta de acceso se conservan **mientras el acceso esté vigente**. Si el administrador **suspende** el acceso de la persona o de su negocio, los datos se conservan para poder reactivarlo, pero la persona no puede entrar. Cuando el administrador **borra** el acceso, se elimina el registro del usuario (correo, nombre, rol, negocio, identificador de Google y último acceso). El registro de auditoría se **conserva sin correo**, solo con el número interno, porque está encadenado para detectar alteraciones y sirve como prueba de seguridad. Si el administrador **borra un negocio cliente**, se borran también las cuentas de acceso de todas sus personas (sección 4C). Los respaldos hechos antes del borrado pueden contener todavía esos datos hasta que el administrador los borre (sección 10).

**Derechos.** Cada usuario puede pedir conocer, corregir o borrar sus datos de acceso, o retirar su autorización, como se explica en la sección 8.

## 4C. Negocios clientes: separación, administrador, suspensión y borrado

**Datos separados.** Cada negocio cliente tiene sus propios datos, aparte de los de los demás: su base de datos, sus respaldos, sus fotos y videos de trabajo, sus canciones y sus registros quedan en una carpeta propia. Los usuarios de un negocio solo ven la información de su negocio.

**Conexiones propias.** Cada negocio conecta su propia cuenta de Google Drive (y, si quiere, Calendar) y su propia cuenta de Composio para Instagram y Facebook. Esos accesos se guardan cifrados, separados por negocio, y nunca se usan para leer el Drive ni publicar en las redes de otro negocio.

**Lo que se comparte con REDXORIA:**
- **La aplicación de Google de REDXORIA.** Al conectar su Drive, el negocio da permiso en Google a la aplicación REDXORIA (alcances y compromisos de la sección 4A). [PENDIENTE: mientras la aplicación no esté **verificada por Google**, solo pueden usarla cuentas registradas como de prueba; ver la lista de requisitos previos.]
- **La cuenta de REDXORIA en Anthropic (Claude).** Salvo que el negocio registre su propia clave, los textos de ese negocio que se envían a la IA (sección 4A) viajan con la cuenta y la clave de REDXORIA.

**Acceso de los administradores.** Los administradores de la plataforma (el superadministrador y los que él agregue) ven la lista de negocios y de sus personas (nombre del negocio, correos, nombres, estado y último acceso) y pueden entrar al panel de cada negocio cliente («Viendo como») para ver y gestionar su información (contenido, canciones, textos, publicaciones, métricas y estado de las conexiones), para configurar el servicio, dar soporte y supervisarlo. Pueden reemplazar o borrar las conexiones y claves de un negocio, pero **no pueden leerlas**: la pantalla nunca las muestra. Cada ingreso queda en el registro de auditoría. El negocio debe saber que sus datos son visibles para ese personal de soporte (el aviso del pie del panel lo dice). El personal técnico de Railway y de Vercel puede tener acceso a la infraestructura según sus propias condiciones (sección 7).

**ID y secreto del cliente OAuth de Google (de la plataforma).** Para que las personas entren con «Continuar con Google» y para que cada negocio conecte su Drive y su Calendar, REDXORIA usa **una sola aplicación de Google** con un ID y un secreto de cliente. Son de **REDXORIA, no de cada negocio**: los guarda únicamente el **superadministrador**, desde la pantalla «Negocios» (sección «Inicio de sesión con Google»), con código de confirmación. Se guardan cifrados en el servidor (Railway), no se vuelven a mostrar, no se envían a negocios, a la IA ni a otros proveedores, y solo el superadministrador entrando con su cuenta de Google puede cambiarlos o borrarlos. No son datos personales, pero sí un secreto de seguridad: quien los tuviera podría hacerse pasar por la aplicación REDXORIA ante Google.

**Acceso de emergencia.** Existe un acceso de emergencia sin Google, solo para el **primer arranque** o cuando no se puede entrar con Google: quien tiene acceso a la consola del servidor (Railway) lee un token de un solo uso que caduca a los pocos minutos y abre una sesión de administrador. Esa sesión puede guardar el ID y el secreto de Google **solo una vez, mientras todavía no haya ninguno guardado**; después, solo el superadministrador con su cuenta de Google puede cambiarlos. Cada acceso de emergencia queda en el registro de auditoría (evento `auth.acceso_emergencia`, sin correo, con el origen «acceso-local»); si no se puede escribir en la auditoría, el acceso se permite igual y queda en el registro técnico. Quien controle la cuenta de Railway puede usarlo, por lo que esa cuenta debe estar protegida (sección 9).

**Suspensión.** Si el administrador suspende a un negocio, sus personas ya no pueden entrar y se cierran sus sesiones, pero sus datos y conexiones se conservan para poder reactivarlo.

**Borrado de un negocio cliente (supresión de sus datos).** Cuando un negocio deja de ser cliente y pide borrar sus datos (sección 8), o cuando termina el servicio, el administrador puede borrarlo desde la pantalla «Clientes». Para evitar errores, el negocio debe estar suspendido antes, y el administrador debe escribir el nombre del negocio y un código de confirmación. **El borrado no se puede deshacer.** Si el negocio quiere conservar sus datos, el administrador puede hacerle un respaldo cifrado antes de suspenderlo y entregárselo. Ese respaldo no incluye las canciones: el negocio debe conservar sus archivos originales.

Se borra, en el motor (Railway):
- Su base de datos: publicaciones, aprobaciones, historial, métricas, ajustes y todo lo que REDXORIA guardó para ese negocio (por ejemplo, versiones de su documento maestro con los correos de sus editores, y los datos de sus fuentes autorizadas).
- Sus respaldos guardados en la carpeta de REDXORIA, sus fotos y videos de trabajo, sus canciones y sus registros.
- Sus claves y accesos guardados: el acceso a su Drive y Calendar, su clave de Composio, su clave propia de Claude si la registró y la clave de su registro de auditoría.
- El registro del negocio y las cuentas de acceso de todas sus personas.

No se borra con esa opción, porque está fuera de REDXORIA o se guarda como prueba:
- Lo ya publicado en sus redes (Instagram, Facebook u otras). Debe borrarlo el negocio.
- Lo que está en su cuenta de Google: las carpetas, copias y el calendario creados por REDXORIA, y los respaldos que el negocio guardó allí. El borrado tampoco quita el permiso dado a la aplicación REDXORIA en su cuenta de Google: el negocio puede quitarlo en https://myaccount.google.com/permissions.
- Su cuenta en Composio, las redes que conectó allí y los registros que Composio guarda según sus reglas (hasta 1 año), ni lo que Anthropic conserve según sus condiciones. El negocio puede borrar su clave y desconectar sus cuentas en Composio.
- La constancia en el registro de auditoría: queda el evento «clientes.borrar» con el número interno del negocio y cuántas personas tenía, **sin el nombre del negocio ni correos**, y los registros anteriores sobre ese negocio, que ya se guardaban solo con números internos. Se conservan porque el registro está encadenado para detectar alteraciones y sirve de prueba de que la supresión se hizo.
- Los respaldos de la plataforma hechos antes del borrado: contienen todavía el nombre del negocio y los correos y nombres de sus personas (no sus publicaciones ni sus claves). Si se restaurara uno, el negocio y los accesos volverían a aparecer, sin sus datos; en ese caso el administrador debe borrarlo de nuevo. El administrador debe borrar esos respaldos cuando ya no los necesite.
- Las copias o registros que Railway o Vercel guarden por su cuenta, según sus propias reglas.

Después de borrar, el administrador confirma por escrito al negocio qué se borró y qué debe hacer él mismo (redes, Google y Composio). [PENDIENTE: el abogado debe confirmar si hay datos que la ley o el contrato obligan a conservar (Ley 1581, art. 15; Decreto 1377, art. 9, hoy compilado en el Decreto 1074 de 2015, verificar vigencia) y que el borrado se haga solo por instrucción del negocio cuando REDXORIA actúe como encargado.]

**Quién responde por los datos de cada negocio.** Cada negocio cliente responde por el contenido que sube y por los datos personales que haya en él (por ejemplo, personas en sus fotos, editores de su documento maestro o sus propias fuentes autorizadas), y debe tener las autorizaciones necesarias de esas personas. REDXORIA los trata solo para prestarle el servicio y siguiendo sus instrucciones. [PENDIENTE: contrato de transmisión de datos con cada negocio; Ley 1581, art. 25, y Decreto 1377, art. 25, verificar vigencia.]

## 4D. Dónde corre REDXORIA: Vercel y Railway

REDXORIA se publica por Internet con dos proveedores de infraestructura:
- **Vercel** sirve el panel (lo que se ve en el navegador) y funciona como puerta: reenvía las peticiones al motor. Por Vercel pasan las peticiones del navegador, incluida la cookie de sesión y los datos que se ven en pantalla, y las canciones al subirlas o escucharlas. Vercel puede guardar registros técnicos de las peticiones (por ejemplo, dirección IP, fecha, ruta) según sus propias reglas.
- **Railway** ejecuta el motor, que está encendido todo el tiempo: base de datos, procesamiento de videos, reloj de publicaciones, respaldos, registros y archivos de secretos cifrados. [PENDIENTE: región y país de los servidores.]

Consecuencias:
- **Datos fuera de Colombia.** Los datos de todos los negocios y usuarios quedan en servidores en el extranjero: es una **transferencia o transmisión internacional de datos** (sección 7).
- **Secretos.** Los accesos a Google, Composio y Claude se guardan en el motor en un archivo cifrado por negocio. La clave maestra la guarda Railway como variable secreta y el administrador conserva una copia en un gestor de contraseñas. Quien controle la cuenta de Railway podría llegar a esos secretos; por eso solo el administrador debe tener acceso, con verificación en dos pasos.
- **Registros del proveedor.** Railway guarda los registros técnicos del motor, que incluyen los códigos de confirmación de un solo uso. El motor no escribe en ellos los comprobantes ni los permisos de Google. [PENDIENTE: plazo de conservación de registros de Railway y Vercel y confirmar que no contienen correos ni claves.]
- **Conexión cifrada.** Todo el acceso es por HTTPS.
- **Si se deja de usar el servicio.** El administrador debe borrar en Railway el disco de datos y la clave maestra, y en Vercel el proyecto, y decidir qué hacer con los respaldos (sección 10).

## 5. Finalidades

1. Preparar, programar, aprobar y publicar contenido de cada negocio en Facebook e Instagram (por medio de Composio) y preparar paquetes para publicar a mano en WhatsApp y TikTok. Incluye poner de fondo en un video una canción que sube el usuario.
2. Leer contenido del Drive del negocio y, opcionalmente, anotar publicaciones en un calendario dedicado.
3. Generar y mejorar textos con inteligencia artificial (Claude, de Anthropic), recibiendo solo texto del negocio (sección 4A) y promedios; no se envían datos de compradores ni de usuarios de la plataforma.
4. Medir resultados con cifras agregadas y generar informes.
5. Seguridad, auditoría y copias de respaldo cifradas.
6. Cumplir obligaciones legales.
7. Fuentes autorizadas: una vez al día, leer las publicaciones públicas nuevas de las cuentas que dieron permiso, guardar una copia en el Drive del negocio, redactar un texto propio y proponer la publicación en las redes del negocio. Nada se publica sin la aprobación del negocio. No se usan esos datos para publicidad, perfiles ni contacto comercial.
8. Cuentas de acceso: verificar con Google la identidad de quien entra, permitir la entrada solo a correos autorizados, separar la información de cada negocio y registrar los inicios de sesión por seguridad (sección 4B).
9. Soporte y administración del servicio por el administrador (sección 4C).

## 6. Autorización y base de legitimación

**Usuarios (cuentas de acceso).** Antes de registrar un correo, el administrador debe informar a esa persona que tendrá acceso a REDXORIA, qué datos se guardarán (sección 4B), que se guardan en servidores fuera de Colombia (sección 7) y dónde está esta política. La persona da su autorización al aceptar los Términos de uso y esta política en la pantalla de inicio de sesión y al pulsar «Continuar con Google». REDXORIA debe guardar la **versión aceptada y la fecha** (requisito de desarrollo en la lista previa a publicar). En el caso de personas de negocios clientes, el tratamiento también es necesario para prestar el servicio acordado con ese negocio. [PENDIENTE: el abogado debe validar si esa aceptación es una autorización previa, expresa e informada suficiente y demostrable (Ley 1581, art. 9; Decreto 1377, arts. 7 y 8, verificar vigencia) y, para trabajadores de un negocio, quién obtiene la autorización: el negocio o REDXORIA.]

**Datos que el negocio sube de otras personas** (personas en fotos, editores del documento maestro, titulares de fuentes autorizadas, autores de canciones): el **negocio** debe tener su autorización previa, expresa e informada y responde por ello (Términos de uso, §7). REDXORIA no puede verificarlo.

**Fuentes autorizadas.** Antes de registrar una cuenta, el negocio debe tener la **autorización previa, expresa e informada** del titular de esa cuenta, preferiblemente **por escrito** (por ejemplo, un mensaje de WhatsApp o un correo que guarda). Esa autorización debe explicar que: el contenido se leerá por medio de un servicio externo; se guardará una copia en Google Drive; se publicará en las redes del negocio con texto propio y **sin mencionar al autor**; y el titular puede retirar el permiso cuando quiera. Al registrar la cuenta, el negocio marca una declaración (versión v1) y el software guarda el nombre de quien dio el permiso y la fecha. Esa declaración **no reemplaza** el permiso escrito del titular. Si en el contenido aparecen otras personas, también se necesita su autorización. [PENDIENTE: el abogado debe validar el texto del permiso, la prueba de la autorización y la renuncia al crédito frente a los derechos morales de autor.]

## 7. Encargados de tratamiento y transferencia internacional

REDXORIA usa proveedores que tratan datos **fuera de Colombia** (principalmente Estados Unidos y, en el caso de la red de Vercel, varios países). Esto es transmisión o transferencia internacional de datos. [PENDIENTE: el abogado debe validar el cumplimiento del artículo 26 de la Ley 1581 y del título V de la Circular Única de la SIC (verificar vigencia): si el país receptor se considera de nivel adecuado, si hace falta una declaración de conformidad o contratos de transmisión con cada proveedor, y si hay que informar a la SIC. Además, guardar copia de las condiciones de tratamiento de datos (DPA) de cada proveedor.]

| Proveedor | Papel | Qué recibe | Notas |
|---|---|---|---|
| Railway (EE. UU.; [PENDIENTE: confirmar región]) | Encargado: aloja el motor, la base de datos, los archivos y los secretos cifrados | Todo lo que guarda el motor: cuentas de acceso, contenido de los negocios, canciones, respaldos, registros y secretos cifrados; y la clave maestra como variable secreta | Su personal técnico puede tener acceso según sus condiciones. Los registros técnicos se conservan según sus reglas [PENDIENTE: plazo] |
| Vercel (EE. UU., con red de servidores en varios países) | Encargado: sirve el panel y reenvía las peticiones al motor | Las peticiones entre el navegador y el motor, incluida la cookie de sesión, los datos que se ven en el panel, las canciones al subirlas o escucharlas, y la IP del visitante | No debe guardar el contenido de las respuestas (el motor las marca «sin caché»). Guarda registros técnicos según sus reglas [PENDIENTE: plazo] |
| Google (inicio de sesión) | Proveedor de identidad | La solicitud de inicio de sesión. Entrega a REDXORIA el identificador, el correo, si está verificado y el nombre | Alcances `openid`, `email` y `profile`. REDXORIA no envía a Google la lista de correos autorizados ni otros datos de la plataforma |
| Google (Drive, Calendar) | Servicio que el propio negocio conecta | Archivos de contenido del negocio, eventos del calendario dedicado y las copias de fuentes autorizadas en la carpeta «Fuentes autorizadas» | OAuth con la aplicación REDXORIA; alcances `drive.readonly`, `drive.file` y, opcional, `calendar.app.created` (sección 4A) |
| Anthropic (API de Claude) | Encargado: redacta o recomienda textos | Textos del negocio (incluidos los datos aprobados del documento maestro) y promedios de métricas. Nunca archivos de Drive, correos de editores ni datos de cuentas de acceso. En fuentes autorizadas, hasta 500 caracteres del texto original, solo como referencia para no copiarlo | Sin datos de compradores. Los textos de los negocios se envían con la cuenta de REDXORIA, salvo que el negocio registre su propia clave. [PENDIENTE: verificar vigencia de sus condiciones de retención y de no uso para entrenar] |
| Composio (EE. UU.) | Encargado: guarda el acceso a las redes y publica | Texto de la publicación, nombre del archivo, la foto o video (almacenamiento temporal de unas 24 horas) y el acceso a Instagram y Facebook. En fuentes autorizadas, el nombre de la cuenta o enlace de la página y la respuesta con las publicaciones públicas | Guarda registros de cada acción por hasta 1 año, incluido el texto enviado. Informó un incidente de seguridad en mayo de 2026; se usa un proyecto exclusivo y una clave de alcance mínimo, revocables |
| ScrapeCreators (servicio externo, por medio de Composio) | Encargado: lee publicaciones públicas | El nombre de la cuenta o el enlace de la página que se va a leer | Devuelve los enlaces a las fotos y videos. [PENDIENTE: verificar país, términos, retención y si actúa como encargado] |
| Meta (Instagram y Facebook) | Plataforma donde se publica | Las publicaciones y las métricas que devuelve. El software descarga desde sus servidores públicos las fotos y videos de las fuentes autorizadas | Sujeto a los términos y políticas de Meta |
| TikTok y WhatsApp | Plataformas donde el negocio publica a mano | Nada se envía por REDXORIA. El software descarga desde los servidores públicos de TikTok los videos de las fuentes autorizadas | Sujeto a sus propios términos |

**Música de fondo.** Las canciones no se envían como archivo a la IA, a Composio, a Google ni a las redes. La música solo sale mezclada dentro del video que el usuario aprueba: por Composio hacia Instagram y Facebook, o en el paquete que se deja en el Google Drive del negocio. Pasan por Vercel y Railway como el resto del panel.

REDXORIA no vende ni cede datos a terceros para publicidad. El nombre de quien dio el permiso en una fuente autorizada nunca se envía a la IA ni a otros proveedores distintos de los de infraestructura (Railway y Vercel). Los datos de las cuentas de acceso no se envían a Anthropic, Composio ni Meta.

## 8. Derechos del titular (hábeas data)

Toda persona cuyos datos se traten tiene derecho a (Ley 1581, art. 8):
- Conocer, actualizar y rectificar sus datos.
- Solicitar prueba de la autorización otorgada.
- Ser informada sobre el uso que se ha dado a sus datos.
- Presentar quejas ante la Superintendencia de Industria y Comercio (SIC).
- Revocar la autorización y/o solicitar la supresión del dato, cuando no se respeten los principios y garantías.
- Acceder gratuitamente a sus datos.

**Cómo ejercerlos:** escriba a redxoria@gmail.com [CONFIRMAR] o a [PENDIENTE: dirección física], indicando nombre, documento, descripción clara de lo que pide y un medio para responderle. Si sus datos los tiene un negocio cliente como responsable (por ejemplo, usted aparece en sus fotos), también puede pedirlo directamente al negocio; REDXORIA le ayudará a darle trámite.

**Plazos legales (verificar vigencia):** las consultas se responden en máximo 10 días hábiles (prorrogables 5 más, con aviso); los reclamos en máximo 15 días hábiles (prorrogables 8 más). Si el reclamo está incompleto, se le pide completarlo en 5 días. Antes de acudir a la SIC debe agotar este trámite.

### Usuarios de la plataforma (cuentas de acceso)

Quien tenga una cuenta de acceso puede, escribiendo al correo de la sección 1 o pidiéndolo a su administrador:
1. **Conocer** qué datos de acceso hay sobre usted (correo, nombre, rol, negocio, estado, último acceso y sus registros de inicio de sesión).
2. **Corregir** su nombre o su correo. Si cambia de correo, el administrador borra el acceso anterior y registra el nuevo.
3. **Retirar su autorización y pedir el borrado** de su cuenta de acceso. El administrador la borra: se elimina el registro del usuario y la persona ya no podrá entrar. El registro de auditoría se conserva sin correo, como explica la sección 4B. [PENDIENTE: el abogado debe validar que conservar la auditoría con número interno sea compatible con la solicitud de supresión.]

Si una persona de un negocio deja de trabajar allí, el negocio debe avisar al administrador para que borre su acceso.

### Negocios clientes: pedir que se borren todos sus datos

Un negocio cliente puede pedir en cualquier momento que se borren sus datos (derecho de supresión; Ley 1581, arts. 8 y 15, verificar vigencia), escribiendo al correo de la sección 1. Lo debe pedir su dueño o representante. Al recibir la solicitud, el administrador:
1. Si el negocio lo pide, le entrega antes un respaldo cifrado de sus datos (no incluye las canciones).
2. Suspende al negocio y lo borra en la pantalla «Clientes», como explica la sección 4C.
3. Borra los respaldos de la plataforma hechos antes del borrado cuando ya no los necesite, y no los restaura sin volver a borrar al negocio.
4. Le responde por escrito, dentro de los plazos de esta sección, confirmando qué se borró, qué quedó (la constancia en la auditoría, sin nombre ni correos) y qué debe hacer él mismo: borrar lo publicado en sus redes si lo desea, quitar el permiso en https://myaccount.google.com/permissions y borrar su clave y desconectar sus cuentas en Composio.

Cada persona de ese negocio conserva además los derechos explicados arriba para su propia cuenta de acceso.

### Retirar el permiso de una fuente autorizada

Quien haya dado permiso para usar el contenido de su cuenta puede retirarlo en cualquier momento, sin dar explicaciones, escribiendo al correo de la sección 1 o por el mismo medio por el que dio el permiso. Al recibir el aviso, el negocio debe:
1. Quitar la fuente en REDXORIA y retirar las piezas que esperan aprobación. Desde ese momento el software deja de leer esa cuenta.
2. Borrar las copias guardadas en la carpeta «Fuentes autorizadas» de su Google Drive.
3. Eliminar de sus redes lo que ya se había publicado con ese contenido, si el titular lo pide.
4. Responderle al titular confirmando lo que se hizo.

El software conserva el registro de que la cuenta fue autorizada y luego quitada (nombre de la cuenta, nombre de quien dio el permiso y fechas) como prueba de la autorización. [PENDIENTE: el abogado debe fijar por cuánto tiempo y si debe borrarse cuando el titular pida la supresión.]

## 9. Seguridad

- Todo el acceso es por HTTPS, y solo con una cuenta de Google autorizada. No hay contraseñas de usuario. Si el correo de Google no está verificado, o el correo pasó a otra cuenta de Google, no se permite la entrada.
- El inicio de sesión usa protecciones del estándar de Google (OpenID Connect con PKCE, `state` y `nonce` de un solo uso). Los comprobantes y permisos que entrega Google no se guardan ni se escriben en los registros.
- Las sesiones se cierran solas tras 8 horas sin uso o 24 horas en total. Suspender a un negocio cierra sus sesiones.
- Las claves se guardan en un archivo cifrado por negocio con una clave maestra que Railway guarda como variable secreta; no están en el código.
- El token del acceso de emergencia y el ID y el secreto de Google de la plataforma son los secretos más sensibles: el primero se lee solo desde la consola de Railway y caduca en minutos; el segundo está cifrado y no se muestra. Proteger la cuenta de Railway protege ambos.
- Los códigos de confirmación de un solo uso aparecen en los registros de Railway: quien pueda leerlos puede confirmar acciones. Por eso solo el administrador debe tener acceso a la cuenta de Railway, con verificación en dos pasos, y lo mismo a la de Vercel y a la cuenta de Google del administrador.
- Cada negocio tiene su propia carpeta de datos, sus propios respaldos y sus propias claves. Los usuarios de un negocio solo pueden ver su negocio.
- Borrar un negocio cliente solo lo puede hacer el administrador, con el negocio suspendido, escribiendo su nombre exacto y un código de confirmación. Si el borrado falla a mitad, el negocio sigue suspendido y se puede reintentar.
- Cada publicación requiere la aprobación del negocio; la publicación real está apagada hasta que se active.
- Los respaldos van cifrados (AES-256-GCM) con una frase de paso que el software no guarda, y no incluyen claves, permisos de conexión ni las canciones.
- A los proveedores solo se envía lo mínimo necesario. El acceso a Composio y a Google puede revocarse en cualquier momento.
- Registrar una fuente autorizada exige un código de confirmación y queda en la auditoría. Las copias de las fuentes se guardan sin datos de ubicación ni metadatos.
- Limitaciones conocidas: el motor funciona como una sola instancia; no hay copias automáticas del disco más allá de los respaldos que haga el administrador. [PENDIENTE: política de respaldos del disco.]
- En caso de incidente, el responsable evaluará y, si corresponde, reportará a la SIC y avisará a los titulares afectados (verificar vigencia de plazos y obligaciones, incluida la obligación de reportar incidentes de seguridad al RNBD).

## 10. Conservación

Los datos se conservan mientras sean necesarios para las finalidades descritas o la ley lo exija. Referencias: registros de Composio hasta 1 año (política del proveedor, verificar vigencia); archivos temporales para publicar, unas 24 horas; respaldos, hasta que el administrador los borre. [PENDIENTE: el administrador define plazos propios de conservación para base de datos y auditoría.]

Cuentas de acceso:
- Se conservan mientras el acceso esté vigente (también suspendido). Al borrar el acceso se elimina el registro del usuario.
- El registro de inicios de sesión y de cambios de usuarios se conserva en la auditoría, sin correo, con el número interno. [PENDIENTE: fijar por cuánto tiempo.]
- Los respaldos hechos antes del borrado pueden contener la cuenta borrada hasta que se eliminen.
- La cookie `perchas_login` dura como máximo 10 minutos y la cookie `perchas_session` como máximo 24 horas.

Negocios clientes:
- Los datos, respaldos y accesos guardados de cada negocio se conservan mientras sea cliente, también suspendido. Al borrar el negocio (sección 4C) se eliminan del motor de inmediato. Quedan solo la constancia en la auditoría, sin nombre ni correos, y lo que haya en respaldos de la plataforma hechos antes, hasta que se borren. [PENDIENTE: fijar un plazo para borrar los datos de un negocio que deja de ser cliente sin pedirlo (por ejemplo, tantos días tras la baja o la falta de pago), y cuánto tiempo se guardan los respaldos de la plataforma y la auditoría.]

Proveedores de infraestructura:
- Los datos y respaldos guardados en el disco de Railway siguen las mismas reglas de esta sección.
- Los registros técnicos de Railway y Vercel se conservan según sus propias reglas. [PENDIENTE: plazos.]
- Si se deja de usar el servicio, el administrador borra el disco de datos, la clave maestra y el proyecto en el proveedor (sección 4D).

Fuentes autorizadas:
- El texto original de cada publicación leída se borra de la base cuando la pieza pasa a «Por aprobar», o a más tardar a los 30 días.
- El archivo original descargado se borra al terminar de procesarlo; las copias adaptadas en el motor se borran a los 7 días.
- Las copias en la carpeta «Fuentes autorizadas» de Google Drive quedan hasta que el negocio las borre; debe borrarlas si el titular retira el permiso.
- Los datos de la fuente (cuenta, nombre de quien dio el permiso y fechas) se conservan como prueba de la autorización, también después de quitarla (sección 8).

Música de fondo:
- Las canciones se conservan hasta que el usuario las quite de la biblioteca. Al quitarlas, el archivo se borra del motor. Si se borra un negocio, se borran con él.
- El archivo tal como se subió se borra al terminar de limpiarlo; solo se guarda el audio limpio.
- Los respaldos no incluyen las canciones. Sí pueden incluir el nombre de las canciones usadas, porque queda en la base junto a cada publicación.
- Quitar una canción no cambia los videos que ya la tienen ni borra su nombre de esas publicaciones. Las copias de trabajo de los videos con música caducan a los 7 días. Lo publicado en las redes y los paquetes guardados en Google Drive quedan hasta que el negocio los borre.
- En la auditoría queda que se subió, se usó o se quitó una canción, con su identificador, sin su nombre.

## 11. Registro Nacional de Bases de Datos (RNBD)

[PENDIENTE: el abogado debe determinar si REDXORIA y/o cada negocio cliente están obligados a inscribir bases de datos en el RNBD (depende del tamaño de la empresa y del tipo de datos) y quién lo hace. Verificar vigencia del Decreto 090 de 2018 y sus umbrales.]

## 12. Menores de edad

REDXORIA no recoge datos de menores ni está dirigida a ellos. Las cuentas de acceso son solo para personas mayores de edad. No deben usarse imágenes de menores sin autorización de sus representantes legales y respeto del interés superior del menor (Ley 1581, art. 7). Esto aplica también a las fotos y videos que lleguen de fuentes autorizadas.

## 13. Vigencia y cambios

Esta política rige desde la fecha de su publicación en la URL pública [PENDIENTE: URL y fecha]. Los cambios sustanciales se publicarán en esa misma página con nueva versión y fecha, y se avisará a los usuarios y negocios dentro de REDXORIA, pidiendo de nuevo su aceptación cuando el cambio lo exija. Este borrador 0.9 (última actualización: 21 de diciembre de 2026) sustituye a los borradores anteriores y todavía no está publicado. Versiones anteriores de este borrador: 0.8 (2026-12-15), 0.7 (2026-12-15), 0.6 (2026-12-14), 0.5 (2026-12-14), 0.4 (2026-12-14), 0.3 (2026-12-10), 0.2 (2026-12-01), 0.1 (2026-11-26).

# Puesta en marcha: lo que usted debe hacer antes de usar la app de verdad

Esta lista está en **orden**. Haga cada paso y marque la casilla. No se salte pasos: varios dependen
del anterior. Si un paso le pide una clave o un secreto, **péguelo solo donde se indica (el panel o
el sitio oficial). Nunca en un chat, un correo, un documento ni se lo dicte a nadie.**

La app se entrega en **modo SIMULADOR**: hace todo el recorrido, pero no publica nada de verdad y no
gasta dinero en la IA. Puede practicar sin riesgo hasta el paso 9.

Antes de empezar, lea `Manual de usuario.md` (al menos las secciones 3, 5 y 6).

---

## Paso 0. Compruebe que el panel abre

- [ ] Abra la app con el lanzador (`Manual de usuario.md`, sección 3).
- [ ] Debe ver el panel con el menú a la izquierda (Dashboard, Por aprobar, Calendario...) y la cinta
  amarilla **SIMULADOR**.

**Si ve el aviso "Falta compilar el panel: ejecute install.ps1"**: el panel todavía no está compilado
en esta instalación. Ejecute `.\scripts\install.ps1` (compila el panel con Node y crea los accesos
directos del Escritorio) y vuelva a abrir Perchas. Para comprobar sin cambiar nada:
`.\scripts\install.ps1 -Comprobar` (revisa Node, FFmpeg, el panel y los accesos directos).

El programa sirve el panel por sí mismo en `http://127.0.0.1:8765/`; no hay que instalar nada más.
El acceso directo **Perchas Colombia AI** del Escritorio abre la pantalla **Inicie sesión**
(«Continuar con Google»). **La primera vez**, registre su correo como administrador:
`.\scripts\Crear-Administrador.ps1 -Correo su-correo@gmail.com -Nombre "Su nombre"`. Si Google
falla, `.\scripts\Iniciar-Perchas.ps1 -Emergencia` entra como administrador sin Google. Para pausar o reanudar use el
botón **Automatización activa / en pausa** de la parte superior del panel (**Pausar todo** o **Reanudar**). Solo si el panel no responde: `.\scripts\Pausar-Perchas.ps1`
(pausa de emergencia; se quita con `.\scripts\Pausar-Perchas.ps1 -Reanudar`).

---

## Paso 1. Anthropic (la IA Claude): clave y tope de gasto

La IA se paga por uso, con su propia cuenta de Anthropic.

- [ ] Entre a la consola de Anthropic (el sitio oficial de la empresa) con su cuenta.
- [ ] Cree una **clave de API nueva**, exclusiva para Perchas. Cópiela **solo cuando la vaya a
  guardar** (se muestra una sola vez).
- [ ] En la misma consola, ponga un **límite de gasto mensual** que usted pueda pagar tranquilo.
  Este es su **freno externo**: la app también tiene su propio tope, pero el de Anthropic es la última
  barrera.
- [ ] En el panel, vaya a **Conexiones > Inteligencia artificial**, pegue la clave y pulse **Guardar
  clave**. El panel le pedirá el **código de confirmación** (aparece en la ventana del lanzador).
  La clave se guarda solo en el Administrador de credenciales de Windows (servicio
  `PerchasColombiaAI`, nombre `anthropic_api_key`), nunca se vuelve a mostrar y se usa de inmediato,
  sin reiniciar. Para quitarla use **Quitar clave** (también pide código).
- [ ] Ponga el tope mensual en **Configuración > IA > Tope de consumo mensual**. Al 80 % la app
  avisa; al 100 % deja de generar textos.

Mientras ninguna red esté en modo real, la app usa el simulador de textos aunque la clave esté
guardada (la IA real solo se usa cuando alguna red está en real).

---

## Paso 2. Google Cloud (Drive, documento maestro y Calendar)

La guía completa, con capturas de los menús, está en **`docs\integracion-google.md`, Parte A**.
Resumen de lo que debe hacer:

- [ ] **(Recomendado) Use una cuenta de Google dedicada a Perchas**, no su Gmail personal (ver paso 6).
- [ ] Entre a `console.cloud.google.com` y cree un proyecto llamado `Perchas Colombia AI`.
- [ ] Active **Google Drive API** (y **Google Calendar API** si quiere el calendario).
- [ ] Cree la **pantalla de consentimiento** (tipo "Externo") con su correo de contacto.
- [ ] Agregue **solo** estos permisos: `drive.readonly`, `drive.file` y, si quiere calendario,
  `calendar.app.created`. Ninguno más.
- [ ] **Publique la aplicación** ("En producción"). Si la deja en "Pruebas", la conexión caduca cada
  7 días. No hace falta enviarla a verificación de Google.
- [ ] Cree un **cliente de tipo "Aplicación de escritorio"** (no "Aplicación web"). Anote el ID de
  cliente y el secreto: trátelos como una contraseña.
- [ ] En el panel, vaya a **Conexiones > Google Drive y Calendar**, pegue el **ID de cliente** y el
  **Secreto de cliente**, pulse **Guardar credenciales** y luego **Conectar con Google**.
- [ ] En la pestaña de Google verá "Google no ha verificado esta aplicación": pulse **Configuración
  avanzada** y **Ir a Perchas Colombia AI (no seguro)**. Es normal: es su propia aplicación. Marque
  **todas** las casillas de permisos.
- [ ] Vuelva al panel y pulse **Actualizar estado**: debe decir **Conectada**.
- [ ] En **Conexiones > Carpeta raíz de contenido en Drive**, pulse **Elegir carpeta raíz** y escoja
  su carpeta de contenido (por ejemplo `PerchasContenido`), con una subcarpeta por tipo de producto
  (`01_Bordados`, `02_Estampados`...).
- [ ] Revise el **Mapa de categorías** (qué carpeta es cada categoría) y pulse **Guardar mapa**.
- [ ] En **Explorador de Drive**, pulse **Sincronizar ahora** y compruebe que aparecen sus archivos.

Formatos aceptados: fotos JPG, PNG y WEBP (hasta 30 MB) y videos MP4 y MOV (hasta 1 GB y 10 minutos).

---

## Paso 3. Documento maestro (plantilla) y su primera aprobación

El documento maestro es lo único que la IA puede usar como "verdad" sobre precios, promociones,
condiciones y contacto.

- [ ] Cree un **Google Doc** (por ejemplo "Documento maestro Perchas") y copie la plantilla de
  `docs\integracion-google.md`, sección A.5. **Cambie los datos de ejemplo por los reales.** Respete
  los títulos de sección y el formato de precios (`Producto: $12.500 COP`), promociones (con
  `Promoción:`, `Condiciones:` y `Vigencia:` con **dos fechas**) y contacto (`Teléfono: ...`).
- [ ] Mantenga el documento **solo editable por usted** (o por personas de total confianza).
- [ ] En el panel: **Configuración > Documento maestro > Elegir documento maestro**, escoja el
  documento y pulse **Leer el documento ahora**.
- [ ] Si aparece "Con errores", corrija la línea que indica en Google Docs y pulse **Leer el documento
  ahora** otra vez. La app es estricta a propósito.
- [ ] **Primera aprobación (obligatoria).** La primera vez, **todo el documento** queda pendiente de
  su aprobación. En "Cambios pendientes de aprobación", **lea** los cambios y pulse **Aprobar
  cambios**. Mientras no lo haga, la IA no tiene datos con los que trabajar.
- [ ] Desde entonces, cada cambio en precios, promociones, condiciones, contacto o restricciones
  vuelve a pedir su aprobación.

---

## Paso 4. Composio (para publicar en Instagram y Facebook)

Composio es un intermediario: usted conecta su Instagram y su página de Facebook allí una sola vez y
la app le pide "publica esto" cuando usted aprueba. La guía completa está en
**`docs\integracion-composio.md`, Parte 1**. Resumen:

- [ ] Su Instagram debe ser **Business o Creator**, y su página de Facebook debe estar vinculada a
  él y usted debe ser administrador de la página.
- [ ] Lea con calma los términos de Composio (guarde una copia). Tenga presente que Composio guarda
  un registro de cada acción **durante 1 año** (incluye el texto publicado) y que informó un
  incidente de seguridad en mayo de 2026. Por eso se hace lo siguiente.
- [ ] En Composio cree un **proyecto nuevo exclusivo llamado `Perchas`**, sin otros usos.
- [ ] Dentro de ese proyecto conecte **Instagram** y **Facebook (Páginas)** y compruebe que aparezcan
  como activas (`ACTIVE`). **No conecte TikTok ni WhatsApp** para publicar.
- [ ] Cree una **clave de API de proyecto nueva**, con permiso **solo de ejecución de herramientas**
  (alcance mínimo; después no se puede cambiar: si se equivoca, cree otra y elimine la anterior). No
  active la lista de direcciones IP permitidas.
- [ ] En el panel, vaya a **Conexiones > Composio**. Pegue la clave, marque la casilla de
  entendimiento y pulse **Guardar clave**.
- [ ] En **Elegir dónde se publica**, elija la cuenta y la página de Facebook (y, más adelante, la de
  Instagram) y pulse **Guardar elección**.
- [ ] Compruebe que la tarjeta de Facebook diga **Funcionando**.

**Recomendación para el piloto:** deje la cuenta de **Instagram** sin elegir hasta después de que
Facebook funcione. El modo real es **por red** (ver el paso 9): en el piloto solo se activa Facebook.

---

## Paso 5. Seguridad del computador (BitLocker y contraseña de Windows)

Esta es una recomendación de seguridad que **solo usted** puede cumplir (decisión ADR-017). El
instalador avisa si falta; no se detiene.

- [ ] **Contraseña o PIN en su cuenta de Windows.** Sin ella, el Administrador de credenciales no
  protege las claves. Active también el bloqueo automático de pantalla (por ejemplo, a los 5
  minutos).
- [ ] **BitLocker activo** en el disco del sistema (Panel de control > Cifrado de unidad BitLocker).
  Si alguien roba o accede físicamente al computador, sin BitLocker puede leer sus datos. **Guarde la
  clave de recuperación de BitLocker** en un lugar seguro **fuera** del computador.
- [ ] Antivirus (Microsoft Defender) activo.
- [ ] Vuelva a ejecutar `.\scripts\install.ps1` y confirme que ya no aparecen avisos de BitLocker ni
  de contraseña.

---

## Paso 6. Cuenta de Google dedicada (recomendado)

Decisión C-11: use una **cuenta de Google creada solo para Perchas** como dueña de la carpeta de
contenido y del documento maestro, en vez de su Gmail personal.

**Por qué:** la app lee su Drive. Si alguien robara el permiso, con una cuenta personal podría leer
**todo** su Drive personal; con una cuenta dedicada solo ve lo de Perchas. También le permite revocar
el acceso sin afectar nada personal.

- [ ] Cree la cuenta de Google dedicada (con verificación en dos pasos).
- [ ] Haga con **esa** cuenta los pasos 2 y 3 (o mueva allí la carpeta y el documento).
- [ ] Si más adelante cambia de cuenta al reconectar, la app lo detecta: le pedirá desconectar y
  volver a conectar, y puede que deba elegir otra vez la carpeta raíz.

---

## Paso 7. Política de privacidad y revisión del abogado

La app no guarda datos de sus clientes por diseño, pero igual maneja datos suyos y usa terceros
(Google, Anthropic, Composio, Meta), por lo que necesita una política de privacidad (Ley 1581 de
2012).

- [ ] Abra `docs\legal\politica-de-privacidad.md`. Complete los campos marcados **[PENDIENTE]**:
  razón social o nombre del titular, NIT o documento, dirección, correo para consultas, teléfono,
  persona que atiende solicitudes, fecha de publicación y plazos de conservación.
- [ ] La política también se muestra dentro del panel (copia en `frontend\src\legal\`): pida a la
  persona técnica que ambas copias queden iguales.
- [ ] Pida a un **abogado colombiano** que revise la política y los términos
  (`docs\legal\terminos-de-uso-interno.md`) y el checklist `docs\legal\cumplimiento-plataformas.md`.
  Puntos que debe revisar: transferencias internacionales de datos, si debe inscribir bases de datos
  en el RNBD, autorización de empleados y de personas que aparezcan en imágenes, y titularidad de los
  contenidos hechos con IA.
- [ ] Decida dónde se publica la política si necesita una dirección pública (por ejemplo, su página o
  sus redes). Ya no se usa Vercel; la política se muestra dentro del panel.
- [ ] Revise las condiciones vigentes de Meta, TikTok, WhatsApp, Composio y Anthropic y anote la
  fecha de la revisión.

Hasta que el abogado revise, los documentos legales son **borradores**.

---

## Paso 8. Respaldo inicial

- [ ] Haga un primer respaldo en **Respaldos > Crear respaldo ahora** (frase de paso de **12 o más
  caracteres**, guardada en un lugar seguro). Sin destino se guarda en la carpeta de respaldos de la
  app. El panel sugiere **Documentos\Respaldos Perchas** y las unidades USB conectadas; guardar en
  cualquier otra carpeta pide el código de confirmación. Las carpetas de red no se admiten: copie el
  archivo a la red a mano si lo necesita.
- [ ] Copie el archivo a un USB o a otra unidad.
- [ ] Use **Comprobar** con la frase de paso para verificarlo.
- [ ] Para llevar un respaldo a otro computador: en el equipo nuevo use **Importar respaldo** (archivo
  `.pcbk`); queda listo para restaurar con su frase de paso y el código. Al restaurar, el modo real
  queda apagado en todas las redes, la aprobación por publicación vuelve a estar activa y la
  automatización queda en pausa.

---

## Paso 9. Prueba piloto (todavía en simulador)

Objetivo: practicar el recorrido completo sin publicar nada real.

- [ ] Confirme que la cinta amarilla **SIMULADOR** está visible.
- [ ] Pulse **Publicación manual**, elija un archivo, escriba un texto de prueba, marque Facebook y
  una fecha cercana, y **Programar publicación**.
- [ ] Vaya a **Por aprobar**, revise y **apruebe** (o pruebe **Editar texto** con un precio que no
  esté autorizado, para ver cómo el filtro lo rechaza).
- [ ] Compruebe en **Historial** que aparece como publicada **simulada**.
- [ ] Pruebe **Pausar todo** y **Reanudar** (este pide el código: léalo en la ventana de PowerShell).
- [ ] Pruebe aprobar una pestaña de WhatsApp o TikTok y mire que aparezca la carpeta **Para WhatsApp** o
  **Para TikTok** en Drive.

---

## Paso 10. Primera publicación real en Facebook (piloto con autorización expresa)

**No haga este paso hasta cumplir todo lo anterior.** Es la primera vez que algo sale de verdad a su
página de Facebook, con su nombre.

Condiciones previas (todas):

- [ ] Pasos 1 a 9 hechos. Respaldo reciente guardado.
- [ ] Política de privacidad completa y revisada por el abogado (paso 7).
- [ ] BitLocker y contraseña de Windows activos (paso 5).
- [ ] Composio configurado con la cuenta y página de Facebook en **Funcionando** (paso 4).
- [ ] Clave de Claude guardada y tope de gasto puesto en Anthropic (paso 1).
- [ ] **Autorización expresa y por escrito de usted**, registrada en la Bitácora del proyecto (la
  regla de seguridad F8-10 exige esa autorización antes de la primera publicación real).

**Cómo y quién activa el modo real (ADR-024: por red y fuera del navegador)**

1. **Quién decide:** solo usted, el dueño, con su autorización por escrito.
2. **Cómo se activa:** red por red, con un script en su computador, **con Perchas cerrada**:
   `.\scripts\Activar-ModoReal.ps1 -Red facebook` (también `instagram`, `whatsapp`, `tiktok`).
   El script le explica qué significa y le pide **escribir a mano** la frase exacta
   `ACTIVAR FACEBOOK EN REAL` (nunca se acepta por parámetro). El cambio queda en la auditoría
   firmada. El panel y la API **no pueden activarlo**.
3. **Qué cambia al encenderlo para esa red:** lo que usted apruebe para esa red se publica de verdad
   (en WhatsApp y TikTok el programa deja el paquete listo en Drive y usted publica desde el celular).
   Las publicaciones de esa red que ya estaban aprobadas en simulador **vuelven a "Por aprobar"** con
   el motivo "cambio a modo real: vuelva a aprobar". La IA usa Claude de verdad (con costo) en cuanto
   alguna red está en real. Cada publicación sigue necesitando su aprobación y los límites diarios
   siguen vigentes.
4. **Cómo se ve:** en **Conexiones > Publicación real** y en la cinta superior se ve qué redes están en real
   (la cinta **SIMULADOR** solo se muestra si ninguna lo está).
5. **Cómo se vuelve atrás:** desde el panel (**Conexiones > Publicación real**, botón de volver a simulador
   de esa red, sin código) o con `.\scripts\Desactivar-ModoReal.ps1 -Red facebook`. Ante una
   emergencia pulse **Pausar todo** (o use `.\scripts\Pausar-Perchas.ps1`).

**Cuando esté activado, haga la prueba así:**

- [ ] Prepare **una sola** publicación para Facebook, con un texto simple y un precio/promoción
  verdaderos del documento maestro.
- [ ] En **Por aprobar**, apruebe **solo la pestaña de Facebook**. Rechace las de Instagram.
- [ ] Espere la hora. La app publica, **comprueba en Facebook que la publicación existe y guarda su
  enlace**; solo entonces la marca como publicada.
- [ ] Abra la página de Facebook y confirme que salió bien (texto, foto, enlace).
- [ ] Revise en **Registro de errores** y en las notificaciones que no haya avisos.
- [ ] Si algo salió mal: **Pausar todo**, y avise a la persona técnica. Con esa primera prueba real se
  ajustan los datos que Composio todavía no ha confirmado (ver `Limitaciones y pendientes.md`).
- [ ] Anote en la Bitácora el resultado.

Solo después de varios días sin problemas, evalúe conectar Instagram siguiendo el mismo método.

---

## Resumen: qué hace usted y qué hace la persona técnica

| Usted | La persona técnica |
|---|---|
| Crear la clave de Claude, poner el tope de gasto y pegar la clave en el panel | Instalar y compilar el panel (`install.ps1`) |
| Crear el proyecto de Google y la cuenta dedicada | Instalar, actualizar y verificar el programa |
| Escribir y aprobar el documento maestro | Verificar que el panel abre y las conexiones funcionan |
| Crear el proyecto y la clave de Composio y pegarla en el panel | Acompañarle al ejecutar `Activar-ModoReal.ps1` (la frase la escribe usted) |
| Activar BitLocker y la contraseña | Corregir fallos |
| Completar la política y llevarla al abogado | Mantener iguales las copias de la política |
| Aprobar cada publicación | |

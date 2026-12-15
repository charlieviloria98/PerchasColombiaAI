# Manual de usuario de Perchas Colombia AI

Este manual es para usted, el dueño. No necesita saber de programación. Si un paso le parece
difícil, pídale ayuda a la persona técnica que le instaló el programa.

Documentos hermanos (en esta misma carpeta):

- `Puesta en marcha.md`: lo que usted debe hacer **antes** de usar la app de verdad.
- `Guia de mantenimiento.md`: qué hacer cuando algo falla o hay que revisar el equipo.
- `Limitaciones y pendientes.md`: lo que la app no hace o hace a medias.

---

## 1. Qué hace la app, en pocas palabras

Perchas Colombia AI le ayuda a publicar en sus redes sociales (Facebook, Instagram, TikTok y
WhatsApp) sin que usted tenga que armar cada publicación.

1. Lee las fotos y videos que usted guarda en una carpeta de Google Drive.
2. Elige cuál publicar según las prioridades que usted definió.
3. Pide a una inteligencia artificial (Claude, de la empresa Anthropic) que escriba el texto, usando
   **solo** los datos de su "documento maestro" (precios, promociones, contacto).
4. Un filtro automático revisa el texto y lo rechaza si trae algo no autorizado.
5. **Usted aprueba cada publicación** en la pantalla "Por aprobar". Sin su aprobación no sale nada.
6. A la hora programada, la app publica en Facebook e Instagram. Para TikTok y WhatsApp deja el
   archivo y el texto listos en Drive y usted publica a mano desde el celular.

Tres ideas que conviene recordar:

- **Todo corre en su computador.** El panel solo se abre en su propio equipo; no se puede abrir
  desde Internet ni desde otro aparato.
- **La app nunca borra ni cambia sus archivos originales de Drive.** Trabaja con copias.
- **Hay un modo SIMULADOR.** Mientras esté activo (una cinta amarilla que dice SIMULADOR), la app
  hace todo el recorrido pero no publica nada de verdad. La app se entrega en este modo.

Palabras que verá:

| Palabra | Qué significa |
|---|---|
| Panel | La pantalla de la app, con el menú a la izquierda. |
| Lanzador | El acceso que arranca la app (ver sección 3). Es una ventana de PowerShell, de fondo azul. |
| Documento maestro | Un documento de Google que usted escribe con sus datos comerciales. |
| Franja | Una de las dos horas del día en que se publica (por defecto 8:30 a. m. y 5:30 p. m.). |
| Red asistida | Red donde la app no publica sola (TikTok y WhatsApp). Usted publica desde el celular. |
| Modo real | Cuando una red está en modo real, la app publica de verdad en ella. Se activa **red por red** y está **apagado** de fábrica. |

---

## 2. Instalación desde cero en Windows 10

Esta parte la hace normalmente la persona técnica. Se hace una sola vez.

**Lo que el equipo necesita antes de empezar**

- Windows 10 con PowerShell 5.1 (viene con Windows 10).
- Python 3.12 instalado en esta ruta exacta:
  `C:\Users\ADMIN\AppData\Local\Programs\Python\Python312\python.exe`
- Recomendado: Microsoft Edge (el lanzador lo usa para abrir el panel), una contraseña o PIN en su
  cuenta de Windows y BitLocker activo. El instalador lo comprueba y avisa, pero no se detiene.
- FFmpeg instalado (es el programa que prepara los videos). El instalador **no** lo comprueba;
  ver `Guia de mantenimiento.md`, sección "Falla FFmpeg".

**Pasos**

1. Abra el menú Inicio, escriba `PowerShell` y ábralo. Para que el instalador también cree la regla
   de seguridad del cortafuegos (firewall), ábralo como administrador: clic derecho sobre
   "Windows PowerShell" y "Ejecutar como administrador".
2. Entre a la carpeta del programa. Escriba y pulse Entrar:

   ```powershell
   cd C:\Users\ADMIN\Proyectos\perchas-colombia-ai
   ```

3. Ejecute el instalador:

   ```powershell
   .\scripts\install.ps1
   ```

   (La persona técnica usa `.\scripts\install.ps1 -Dev`, que instala además las herramientas de
   revisión. Para uso diario basta sin `-Dev`.)

4. Espere. El instalador crea un entorno propio para el programa, instala las piezas con
   verificación de integridad, protege la carpeta de datos para que solo su usuario la lea,
   comprueba el equipo y prepara la base de datos.
5. Al final verá `Instalación completada sin avisos` (letras verdes) o
   `Instalación completada con N aviso(s) de seguridad` (letras amarillas). Un aviso no impide
   usar la app, pero conviene atenderlo. Los más comunes:
   - "BitLocker NO está activo": active el cifrado del disco (ver `Puesta en marcha.md`).
   - "La cuenta NO tiene contraseña": póngale contraseña o PIN a su usuario de Windows.
   - "No hay regla de firewall": vuelva a ejecutar el instalador como administrador.
6. Si Windows dice que la ejecución de scripts está deshabilitada, avise a la persona técnica: es
   un permiso de Windows que ella debe habilitar.

Se puede ejecutar el instalador otra vez sin problema: no borra sus datos.

Sus datos quedan en `C:\Users\ADMIN\AppData\Local\PerchasColombiaAI\` (fuera de la carpeta del
programa). Las claves (Google, Composio, Claude) no se guardan en archivos: van al
**Administrador de credenciales de Windows**.

---

## 3. Abrir y cerrar la app (el lanzador)

**Abrir**

1. Abra PowerShell y escriba:

   ```powershell
   cd C:\Users\ADMIN\Proyectos\perchas-colombia-ai
   .\scripts\Iniciar-Perchas.ps1
   ```

2. En la ventana de PowerShell verá `Iniciando Perchas Colombia AI ...` y luego
   `Listo. Abriendo el panel`.
3. Se abre una **ventana propia** de Microsoft Edge con el panel. No tiene barra de direcciones ni
   pestañas: es normal. Esa ventana usa un perfil de navegador exclusivo, sin extensiones, para que
   ningún otro programa pueda manejar el panel por usted.
4. Aparece la pantalla **Inicie sesión**. Pulse **Continuar con Google** y elija su cuenta. Solo
   entran los correos que el administrador registró en la pantalla **Clientes**; no hay contraseñas
   propias de Perchas.
   - **La primera vez** registre su propio correo como administrador. En PowerShell, desde la carpeta
     del proyecto, escriba:
     `.\scripts\Crear-Administrador.ps1 -Correo su-correo@gmail.com -Nombre "Su nombre"`
   - **Acceso de emergencia** (si Google falla o el administrador quedó sin acceso): cierre Perchas y
     ábrala con `.\scripts\Iniciar-Perchas.ps1 -Emergencia`. Entra como administrador sin Google,
     una sola vez, durante los primeros 120 segundos, y queda registrado en la auditoría.

**Importante: no cierre la ventana de PowerShell mientras use la app.** Esa ventana es el
"corazón" del programa. Además es donde aparece el **código de confirmación** (sección 12).

Si Perchas ya estaba abierta, el lanzador lo avisa y abre otra ventana del panel. Si le pide iniciar
sesión, pulse **Continuar con Google**.

**Clientes y personas con acceso.** El administrador ve la pantalla **Clientes** (menú
Administración). Allí crea clientes, da acceso a sus correos, suspende un cliente y pulsa
**Entrar al panel** para verlo. Para **borrar** un negocio que terminó: primero **Suspender acceso**,
después **Borrar cliente**, escriba su nombre y el código de confirmación; se borran para siempre
sus datos en Perchas y el acceso de sus personas (no lo que esté en sus redes, su Drive o su Composio,
ni el permiso que dio en su cuenta de Google). Si el negocio quiere una copia, hágale un respaldo
antes de suspenderlo. Los respaldos de Perchas hechos antes todavía tienen su nombre y los correos de
sus personas: bórrelos cuando ya no los necesite. Después, avísele por escrito qué se borró (hay un
modelo en `docs/legal/avisos-en-la-app.md` §10). Perchas no se puede borrar; una franja arriba indica «Viendo como …». Un usuario cliente solo ve
su propio panel: no ve Conexiones, Respaldos ni Clientes. Agregar o quitar un administrador pide el
código de confirmación. **Cada cliente tiene sus propios datos**: al entrar a su panel verá sus propias
publicaciones, conexiones y respaldos, vacíos al principio; conecte allí sus cuentas (Google, Composio). El
número de cada cliente («Cliente n.º 2») se usa con `-Cliente` en los scripts de modo real. El menú redondo con sus iniciales (arriba a la derecha) muestra quién está
dentro y tiene **Cerrar sesión**.

Si el lanzador dice "Otro programa está usando el puerto", no abre el panel por seguridad: cierre
ese programa o reinicie el computador e intente de nuevo.

**Cerrar**

1. Cierre la ventana del panel (la X de arriba a la derecha).
2. Vaya a la ventana de PowerShell y pulse **Ctrl+C**, o ciérrela con la X.

**Mientras la app está cerrada o el computador apagado, no se publica nada.** Para que las
publicaciones salgan a su hora, el computador debe estar encendido y Perchas abierta.

---

## 4. Recorrido por las pantallas

El menú de la izquierda tiene cuatro grupos. Arriba, en la barra, hay indicadores: estado de
Drive, Claude, Facebook, Instagram, TikTok, WhatsApp y del motor; el botón **Automatización: Activa /
En pausa**; el contador de "Por aprobar"; y la campana de avisos. Si ve la cinta amarilla
**SIMULADOR**, nada se está publicando de verdad.

### Grupo "Hoy"

| Pantalla | Para qué sirve |
|---|---|
| **Dashboard** | Resumen del día: publicaciones de hoy, programadas de la semana, fallidas por revisar, consumo de IA del mes, presupuesto de publicidad usado, estado del sistema, próximas publicaciones. Desde aquí puede ir a "Publicar manualmente". |
| **Por aprobar** | Donde usted revisa y aprueba cada publicación. Es la pantalla más importante (sección 5). |
| **Calendario** | Qué sale y cuándo, con vistas Mes, Semana y Lista. Marca las fechas comerciales (por ejemplo, Día de la Madre). La semana empieza el lunes; hora de Bogotá. |
| **Publicación manual** | Programar usted una publicación: elige un archivo de Drive, escribe el texto, marca las redes y la fecha y hora, y pulsa **Programar publicación**. También pasa por el filtro y por "Por aprobar". |

### Grupo "Contenido"

| Pantalla | Para qué sirve |
|---|---|
| **Historial** | Todo lo que se publicó, programó o falló, con el motivo y el texto usado. |
| **Explorador de Drive** | Ver las carpetas y archivos de su carpeta de contenido y pulsar **Sincronizar ahora**. Solo lectura. |
| **Campañas** | Crear campañas con nombre, fecha de inicio y fin y redes (sección 8). |
| **Prioridades y reglas** | Cuánto peso tiene cada categoría, reglas propias ("nunca publicar X los domingos") y límites de publicación (sección 9). |
| **Competidores** | Su lista de negocios a vigilar (sección 14). |

### Grupo "Rendimiento"

| Pantalla | Para qué sirve |
|---|---|
| **Analítica** | Pestañas: Métricas, Informes, Recomendaciones de la IA, Propuestas y Registro manual (sección 13). |
| **Estadísticas** | Alcance, interacciones y clics por red. |
| **Registro de errores** | Qué falló, qué hacer y botones **Reintentar** y **Marcar como revisado**. |

### Grupo "Sistema"

| Pantalla | Para qué sirve |
|---|---|
| **Conexiones** | Conectar Google (Drive y Calendar), elegir la carpeta raíz de Drive y el mapa de categorías, y conectar Composio (Instagram y Facebook). |
| **Redes sociales** | Una tarjeta por red: si está conectada y si publica de verdad o en SIMULADOR. El botón **Conectar o cambiar cuentas** lo lleva a Conexiones. |
| **Horarios y frecuencia** | Las dos franjas del día (mañana y tarde). Guardar pide código de confirmación. |
| **Control de automatización** | Botón grande **Pausar todo** / **Reanudar** y estado del motor. |
| **Notificaciones** | Avisos del programa y sus ajustes. |
| **Respaldos** | Copias de seguridad cifradas. |
| **Configuración** | Pestañas: IA, Presupuesto de publicidad, Documento maestro y Aprobación. |

También existe la **Política de privacidad** (se abre desde los avisos de Conexiones).

---

## 5. El día a día: revisar y aprobar ("Por aprobar")

**Regla de oro: si usted no aprueba, no se publica.** Si llega la hora y la publicación sigue sin
aprobar, la app la **omite** y le avisa. Nunca publica "por si acaso".

La app prepara cada publicación **con anticipación** para que usted tenga tiempo: la de la tarde se
prepara en la mañana, y la de la mañana siguiente se prepara en la tarde. Cuando hay algo nuevo, le
llega un aviso (campana) y el menú "Por aprobar" muestra un círculo con el número de pendientes.

**Pasos para aprobar**

1. Abra **Por aprobar**. Cada tarjeta es una publicación (un archivo y una hora). Arriba tiene una
   pestaña por red: Facebook, Instagram, TikTok y WhatsApp.
2. En cada pestaña revise:
   - la **vista previa** de la foto o el video;
   - el **Texto que se publicaría**, con sus hashtags;
   - la **Hora programada**, la **Campaña** y la **Promoción** (si tiene);
   - "Por qué se eligió este contenido" (se despliega al pulsarlo).
3. Si todo está bien, pulse **Aprobar** en esa red. Si las redes de la tarjeta están bien, puede usar
   el botón que aprueba todas juntas.
4. La publicación pasa a "Programado" y sale sola a su hora.

Cada red se aprueba por separado. Si algo cambió un instante antes de que usted aprobara, la app se
lo dice ("El contenido cambió mientras lo revisaba") y no aprueba: revise de nuevo.

**Rechazar.** Pulse **Rechazar**, escriba un motivo si quiere (es opcional) y confirme. No sale en
esa red. Su archivo en Drive no se toca.

**Ponerle música a un video.** En los videos por aprobar aparece el recuadro **Música de fondo**:

1. Pulse **Elegir música de fondo**. La primera vez no hay canciones: pulse **Subir canción** y elija
   un archivo **MP3 o M4A** de su equipo o celular (hasta 30 MB y 15 minutos). La app guarda solo el
   audio, sin la carátula ni los datos del archivo, y la canción queda en su biblioteca para otros
   videos.
2. Escuche las canciones con el reproductor y marque la que quiere.
3. Ajuste el **volumen** y decida si conserva el sonido original del video (la canción suena debajo)
   o si deja solo la canción. Si el video va a varias redes, puede usar la misma música en todas.
4. Pulse **Poner esta música**. Tarda unos segundos. Después mire el video en la tarjeta y
   **apruébelo**: poner, cambiar o quitar la música siempre pide su aprobación de nuevo.

Si la canción es más corta que el video, se repite; al final baja el volumen suavemente. El video no
pierde calidad de imagen. Con **Cambiar o quitar la música** puede elegir otra o volver al sonido
original. Las fotos no llevan música.

**Importante:** use solo canciones que tenga derecho a usar en publicidad (propias, libres de
derechos o con licencia comercial). "Libre de derechos" no siempre significa gratis ni para
publicidad: lea la licencia y guárdela. Instagram, Facebook y TikTok pueden silenciar o bajar un video
con música protegida. En TikTok, como usted publica desde el celular, también puede elegir una
canción de la Biblioteca de Música Comercial de TikTok al publicar.

**Si algo cambia después de aprobar.** Justo antes de publicar, la app revisa otra vez. Si cambió el
texto, el archivo o la promoción, la publicación vuelve a "Por aprobar" con el aviso "Necesita su
aprobación de nuevo". Si la promoción ya venció, la publicación se omite.

**¿Se puede apagar la aprobación?** Está encendida de fábrica y sin fecha de fin. Solo usted puede
apagarla, en **Configuración > Aprobación**, con el botón "Desactivar aprobación por publicación" y el
código de confirmación. **No se lo recomendamos**: es la protección principal contra un precio o una
promesa equivocados. Puede volver a activarla con "Volver a activar la aprobación".

---

## 6. Editar textos y por qué el filtro rechaza algunos

**Cómo editar**

1. En la tarjeta, pulse **Editar texto**.
2. Cambie el texto y pulse **Guardar texto**. La app lo revisa **antes** de guardarlo.
3. Si lo rechaza, le explica por qué y **no guarda nada**: corríjalo y guarde de nuevo.
4. Editar **no aprueba**. Después de guardar, pulse **Aprobar**.

**Por qué existe el filtro.** Una inteligencia artificial puede equivocarse o inventar datos. Por eso
cada texto (el que escribe la IA y el que escribe usted) pasa por un filtro automático que **no se
puede apagar**. El filtro solo deja pasar cifras, precios, promociones y contactos que estén en su
documento maestro aprobado. Es estricto a propósito: prefiere rechazar de más que publicar algo
equivocado.

**Los rechazos más comunes, con ejemplos**

| Qué escribió | Por qué se rechaza | Cómo corregirlo |
|---|---|---|
| `Polo bordado desde $39.900` (si el precio autorizado es otro) | **Número no autorizado.** Todo número debe estar en el documento maestro (precios, promociones vigentes, fechas de vigencia, teléfono oficial). Incluye horarios (`8:00 a 17:00`), años, tallas con número y cifras en hashtags. | Use exactamente el precio del documento maestro, o quite la cifra. Si el dato es nuevo, agréguelo al documento maestro y apruebe el cambio. |
| `Escríbanos al 300 987 6543` | Teléfono que no es el oficial. Siempre se rechaza otro número. | Use el teléfono oficial del documento maestro o no ponga teléfono. |
| `20% en todo` o `20 dcto` | Descuento mal escrito. Debe decirse como en la promoción. | Escriba `20% de descuento en bordados personalizados`, igual que en la promoción vigente. |
| `Garantía de por vida`, `Envío gratis`, `Entrega mañana`, `Lo recibes hoy`, `Regalo`, `No se destiñe`, `Sin riesgo` | **Promesa.** Garantías, plazos, envíos, regalos, devoluciones y propiedades de la tela solo pasan si están en las condiciones comerciales aprobadas. | Quite la promesa o agréguela primero, tal cual, a las condiciones del documento maestro y apruebe el cambio. |
| `Mire nuestro catálogo en perchas-tienda.com` o `www.algo.co` | **Enlace.** Solo se permiten los sitios autorizados. También se rechazan los disfrazados (`perchas [punto] com`). | Use el sitio web oficial del documento maestro o quite el enlace. |
| `Gracias :)`, `:D`, `xD`, `^_^`, `8)` y también emojis | **Emojis y caritas.** No hay ninguno autorizado, ni los dibujos ni los hechos con signos. | Quite los emojis y las caritas. |
| `a) Bordados  b) Estampados` | La lista con `a)` y `b)` se confunde con una carita (`8)`) y se rechaza. | Use `a.` y `b.`, o guiones: `- Bordados`. |
| Letras separadas (`p e t r o`), caracteres raros o letras de otro alfabeto | El filtro los trata como intento de saltarse las reglas. | Escriba normal, solo con letras españolas y signos comunes. |
| Un texto demasiado largo | Cada red tiene su límite de caracteres. | Acórtelo. Límites aproximados: Instagram, Facebook y TikTok 2 000; WhatsApp 650. |

Tres detalles útiles:

- El filtro revisa también justo antes de publicar. Si pasa algo raro, la publicación vuelve a "Por
  aprobar" o se omite, y se lo avisa.
- Si la IA entrega tres textos rechazados seguidos, la app se pone en **pausa** y le avisa con una
  notificación crítica. Revise el documento maestro y reanude (sección 16).
- El filtro no entiende el sentido de las frases. Una frase engañosa pero sin cifras ni palabras
  prohibidas podría pasar. **Por eso usted aprueba cada publicación.**

---

## 7. WhatsApp y TikTok: publicar a mano desde Drive

La app **no** publica en WhatsApp ni en TikTok. Hace lo difícil (elige, adapta y escribe) y usted
solo sube.

**Pasos**

1. En **Por aprobar**, pulse **Aprobar** en la pestaña de WhatsApp o de TikTok.
2. La app crea en su carpeta raíz de Drive las carpetas **Para WhatsApp** y **Para TikTok** (la
   primera vez) y deja allí dos archivos:
   - el archivo ya adaptado a esa red (foto o video);
   - un archivo `.txt` con el texto.
   Los nombres llevan la fecha, la franja y la categoría, por ejemplo
   `2026-11-26 10-00 - Gorras`.
3. Le llega una notificación y el trabajo queda como "listo para publicar a mano".
4. En su celular abra la aplicación de Google Drive, entre a "Para WhatsApp" (o "Para TikTok") y
   descargue el archivo.
5. Abra el `.txt`, copie el texto.
6. Publique en WhatsApp (Estado) o en TikTok pegando el texto y subiendo el archivo.

Si la carpeta de Drive no está conectada, la app se lo dice al aprobar y usted puede copiar el texto
directamente desde la pantalla.

Esas dos carpetas no se mezclan con su contenido: la app no las toma como fotos nuevas.

Después, si quiere medir resultados, anote las cifras a mano (sección 13, "Registro manual").

---

## 8. Campañas y promociones

Una campaña es un periodo con un tema (por ejemplo, "Día de la Madre"). Mientras una campaña está
activa y en fechas, la app prefiere los archivos de esa campaña.

**Crear una campaña**

1. Vaya a **Campañas** y pulse **Nueva campaña**.
2. Escriba el **Nombre de la campaña**, la fecha en que **Inicia**, la fecha en que **Termina** y
   marque las **Redes**.
3. Pulse **Guardar campaña**. Queda como **Borrador**.

Al crear la campaña, la app intenta crear en Drive la carpeta `Campañas/AAAA/MM`, para que usted
suba allí los archivos de la campaña. Si no puede crearla, la campaña se guarda igual y usted puede
crear la carpeta a mano.

**Sobre las promociones.** Las condiciones de cada promoción (descuento, condiciones y vigencia)
**se escriben en el documento maestro**, en la sección "Promociones activas":

```
Promoción: Semana del Bordado
Condiciones: 20% de descuento en bordados personalizados
Vigencia: 2026-11-20 a 2026-12-24
```

Una promoción vencida **nunca se publica**: la app la excluye y la vuelve a comprobar antes de
publicar. Una campaña o promoción con publicaciones ya hechas no se borra; se finaliza.

En esta versión, el panel solo permite crear campañas como borrador; no tiene botones para activarlas
ni para agregarles promociones (ver `Limitaciones y pendientes.md`).

---

## 9. Prioridades, reglas y límites

Pantalla **Prioridades y reglas**.

**Prioridades.** Cada categoría (bordados, estampados, dotaciones...) tiene un peso de 0 a 100.
Más peso, más probabilidad de salir. Peso 0 significa que no se elige (salvo en una campaña).

1. Mueva la barra o escriba el número de cada categoría.
2. Pulse **Guardar cambios**.

Las categorías salen del documento maestro y del mapa de carpetas de Drive.

**Reglas propias.** Puede crear reglas como "Sin ofertas los domingos": elija la acción (excluir o
preferir), la categoría, los días, una hora (formato `08:30`) y un factor. Estas reglas son
**solo suyas**: la IA no puede cambiarlas.

**Límites de publicación.** La tarjeta de reglas deja **bajar** los límites, nunca subirlos. Los
topes del programa son fijos:

| Límite | Valor |
|---|---|
| Publicaciones por día (todas las redes) | máximo 8 |
| Publicaciones por red cada día | máximo 8 |
| Separación entre publicaciones de una misma red | 60 minutos |
| Publicaciones atrasadas que se recuperan al encender | máximo 1 por red |

Guardar cambios de límites pide el código de confirmación (sección 12).

**Horarios.** En **Horarios y frecuencia** se cambian las dos franjas (mañana y tarde). Por defecto
son 8:30 a. m. y 5:30 p. m. También pide código.

---

## 10. Calendario comercial

El **Calendario** muestra, además de las publicaciones, las fechas comerciales de Colombia
(2026 a 2028): festivos, Día de la Madre, Amor y Amistad y similares. La app las usa para dar más
peso a las categorías que suelen venderse en esas fechas.

Dos fechas son **por confirmar** (el Carnaval y el regreso a clases, que se estimaron con una regla):
verifíquelas usted.

Las fechas del calendario **nunca crean descuentos ni ofertas** por sí solas.

---

## 11. Presupuesto de publicidad

Vaya a **Configuración > Presupuesto de publicidad**.

- **Presupuesto semanal:** escriba cuánto quiere gastar por semana en publicidad y pulse **Guardar
  cambios**. La semana va de lunes a domingo.
- **Registrar un gasto:** cuando gaste de verdad (por ejemplo, pagando anuncios directamente en
  Facebook), escriba el monto, una nota opcional y pulse **Registrar gasto**.

**Aclaración importante:** Perchas **no compra anuncios**. Solo lleva el registro y le avisa. El
dinero lo mueve usted en la red social.

El consumo de la IA tiene su propio tope, en **Configuración > IA** (sección 19).

---

## 12. El código de confirmación (dónde aparece)

Para las acciones delicadas, la app le pide un **código de 6 dígitos**. Está pensado para que nadie
más (ni un programa extraño) pueda hacerlas por usted.

**Las acciones que lo piden:** reanudar la automatización, cambiar horarios, cambiar límites,
desactivar la aprobación por publicación, restaurar un respaldo y desconectar Google o Composio.
(Pausar **no** lo pide: pausar es siempre seguro.)

**Dónde aparece el código: en la ventana de PowerShell del lanzador, NO en el panel.**

1. En el panel, haga la acción. Se abre una ventana que le pide el código.
2. Vaya a la ventana de PowerShell donde arrancó Perchas.
3. Busque la línea que dice:

   ```
   === CODIGO DE CONFIRMACION: 1234 === (para reanudar la automatización; vale 120 s, un solo uso...)
   ```

4. Escriba esos 6 dígitos en el panel y confirme.

Reglas del código:

- Vale **120 segundos** y se usa **una sola vez**.
- Sirve solo para la acción para la que se pidió.
- Tiene **3 intentos**. Con 5 fallos en 10 minutos, se bloquea 15 minutos.
- Si no lo pidió usted, ignórelo.
- Si el panel dice que el código "falta, venció o no es correcto", pídalo de nuevo.
- Si no ve la línea, la ventana de PowerShell debe estar abierta. Si la cerró, la app también se cerró.

---

## 13. Analítica, informes y métricas

Pantalla **Analítica**, con cinco pestañas.

- **Métricas:** alcance e interacciones agrupados por red, categoría, franja o tipo, comparables con
  el periodo anterior ("Ver el periodo anterior").
- **Informes:** cada semana y cada mes la app arma sola un informe (se genera a diario a las 6:10 a. m.
  lo que falte). Puede generar uno ahora con **Generar informe** y bajarlo con **Exportar CSV** para
  abrirlo en Excel.
- **Recomendaciones de la IA:** pulse **Generar recomendaciones**. La IA solo ve promedios (nunca
  textos, clientes ni teléfonos). Mientras haya menos de 20 publicaciones con métricas, la pantalla
  dice "todavía no hay datos suficientes". Cada idea trae los datos que la sustentan y un nivel de
  confianza. Recuerde: **correlación no es causalidad**; son ideas para probar.
- **Propuestas:** si la IA propone subir o bajar el peso de una categoría, queda aquí como propuesta;
  usted pulsa **Aceptar** o **Rechazar**. La IA nunca toca precios, descuentos, horarios ni límites.
- **Registro manual:** para TikTok y WhatsApp, que usted publica a mano, escriba las cifras de cada
  publicación (alcance, interacciones, guardados, comentarios, compartidos, vistas, clics) y pulse
  **Guardar métricas**. Lo que no escriba se muestra como "no disponible"; la app no inventa ceros.

Las métricas de Facebook e Instagram llegan solas, pero **solo cuando el modo real está encendido**.
En modo SIMULADOR las cifras son de prueba y vienen marcadas como simuladas.

La pantalla **Estadísticas** muestra alcance, interacciones y clics por red.

---

## 14. Competidores

Pantalla **Competidores**. Es su lista personal de negocios que quiere tener a la vista.

1. Complete **Nombre del negocio**, la red principal, el enlace público y una nota (todo opcional
   salvo el nombre).
2. Pulse **Agregar competidor**. Para cambiar uno, edítelo; para quitarlo, **Eliminar**.

**La app nunca abre esos enlaces ni descarga nada de otros sitios.** Solo guarda lo que usted
escribe. No escriba datos de clientes.

---

## 15. Notificaciones

La campana de arriba y la pantalla **Notificaciones** muestran los avisos de la app (nunca llegan por
correo): fallos, presupuesto, informes, cosas que necesitan su decisión.

- **Marcar todas como leídas** y **Mostrar solo los no leídos** ordenan la lista.
- En **Ajustes de avisos** puede apagar los avisos de errores, de presupuesto y el resumen semanal,
  y pulsar **Guardar ajustes**.
- Los avisos de seguridad y los que necesitan una decisión suya (aprobaciones, cambios sensibles
  del documento maestro, respaldos) **siempre** llegan.

---

## 16. Pausar todo en una emergencia

**Si el panel funciona**

1. Pulse el botón **Automatización: Activa** de la barra de arriba (o **Pausar todo** en "Control de
   automatización").
2. Confirme con **Pausar todo**. No pide código. No se publicará nada hasta que usted reanude. Lo ya
   publicado no cambia y lo programado queda guardado.

**Si el panel no responde o no se puede abrir**

1. Abra PowerShell y escriba:

   ```powershell
   cd C:\Users\ADMIN\Proyectos\perchas-colombia-ai
   .\scripts\Pausar-Perchas.ps1
   ```

2. Verá `Perchas en PAUSA`. Esto crea un archivo llamado `PAUSA` que el motor mira justo antes de
   cada publicación. Mientras exista, **no se publica nada**, aunque el panel falle.
3. Para volver a publicar: ejecute `.\scripts\Pausar-Perchas.ps1 -Reanudar` y luego pulse
   **Reanudar** en el panel (pide código).

**Cuándo pausar:** si ve publicado algo equivocado, si sospecha que alguien tiene acceso a su
cuenta, o si el computador se comportó de forma extraña.

La app también se pausa sola cuando detecta algo raro: un salto del reloj, tres rechazos seguidos
de la IA, una cuenta que Composio rechaza, o un registro de auditoría alterado. Siempre se lo avisa.

**Al reanudar** después de una pausa, las publicaciones que ya pasaron de hora no salen de golpe.

---

## 17. Respaldos y restauración

Pantalla **Respaldos**. Un respaldo es una copia cifrada de sus datos y ajustes.

**Crear un respaldo**

1. Pulse **Crear respaldo ahora**.
2. Escriba una **frase de paso** de **al menos 12 caracteres** y repítala (el programa la exige y, si es
   más corta, el aviso lo dice).
3. Marque la casilla que confirma que entiende que, si la olvida, **no se puede recuperar el
   respaldo**. Pulse **Crear respaldo**.
4. La app **no guarda** la frase. Anótela en un gestor de contraseñas o en papel, en un lugar seguro.

Sin elegir destino, el respaldo se guarda en `C:\Users\ADMIN\AppData\Local\PerchasColombiaAI\backups\`.
También puede elegir **otra carpeta** (el panel sugiere **Documentos\Respaldos Perchas** y las unidades
USB conectadas); guardar fuera de la carpeta de la app pide el **código de confirmación**. Las carpetas
de red (`\\servidor\...`) no se admiten: copie el archivo a la red a mano si lo necesita. Para tener una
copia fuera del computador, copie el archivo a un USB o a otra unidad. Haga un respaldo antes de
cualquier cambio importante y de vez en cuando.

**Qué contiene:** su información y ajustes. **No contiene las claves** (Claude, Composio, Google): tras
restaurar hay que volver a conectarlas.

**Comprobar un respaldo.** En la fila del respaldo, pulse **Comprobar**. Sin frase de paso es una
revisión rápida; con la frase se abre y se revisa por completo. Hágalo de vez en cuando.

**Importar un respaldo** (por ejemplo, de otro computador o de un USB): use **Importar respaldo** y elija
el archivo `.pcbk`. El programa lo copia a su carpeta de respaldos con un nombre propio, comprueba que
sea un respaldo de Perchas (tamaño máximo 256 MB) y lo deja en la lista, listo para **Comprobar** y
**Restaurar** con su frase de paso y el código.

**Restaurar** (solo si perdió datos o algo se dañó; solo funciona con respaldos que aparecen en la
lista de esta pantalla, ver `Guia de mantenimiento.md`, sección 5)

1. En la fila del respaldo, pulse **Restaurar**.
2. Escriba la **frase de paso** del respaldo y la palabra **RESTAURAR**.
3. Pida y escriba el **código de confirmación** (sección 12).
4. Confirme con **Restaurar respaldo**.

Qué hace la app: pausa las publicaciones, guarda antes una copia de lo que tenía, revisa que el
archivo no esté alterado, reemplaza los datos y **deja todo en pausa**. Por seguridad, tras restaurar el
**modo real queda apagado en todas las redes** y la **aprobación por publicación queda activa**,
vengan como vengan en el respaldo. Lo vencido se marca como
omitido para que no salga de golpe. Después:

1. Vuelva a conectar Google y Composio y vuelva a guardar la clave de Claude (las claves no viajan).
2. Revise las pantallas.
3. Reanude la automatización.

Los respaldos no se pueden guardar en carpetas del sistema (Windows, Program Files).

---

## 18. Documento maestro y Google (resumen)

El paso a paso de Google y de la plantilla del documento maestro está en `docs\integracion-google.md`
(Parte A) y el resumen para empezar, en `Puesta en marcha.md`. Lo que ve en el panel:

- **Conexiones:** tarjeta "Google Drive y Calendar" (guardar ID y secreto de cliente, **Conectar con
  Google**, **Desconectar Google**), tarjeta "Carpeta raíz de contenido en Drive" (**Elegir carpeta
  raíz**), "Mapa de categorías" (qué carpeta es qué categoría) y la tarjeta de Composio.
- **Configuración > Documento maestro:** **Elegir documento maestro**, **Leer el documento ahora**
  y, cuando hay cambios en precios, promociones, condiciones, contacto o restricciones, la lista de
  cambios con **Aprobar cambios** y **Rechazar cambios**. Mientras no apruebe, la IA sigue usando la
  versión anterior.

Cada cambio sensible del documento maestro **debe ser aprobado por usted**. Edite ese documento
solo usted (o personas de total confianza): lo que dice allí es lo que la app puede publicar.

---

## 19. Configuración de la IA

**Conexiones > Inteligencia artificial** (la clave) y **Configuración > IA** (modelo y tope)

- **Clave de Claude:** péguela en **Conexiones > Inteligencia artificial** y pulse **Guardar clave**; el
  programa pide el código de confirmación. Se guarda solo en el Administrador de credenciales de
  Windows, no se vuelve a mostrar y se usa de inmediato. **Quitar clave** también pide código.

- **Modelo:** Claude Opus 5.5 (el predeterminado), Sonnet 5.5 o Haiku 5.5.
- **Tope de consumo mensual:** el máximo que la app puede gastar en la IA. Al llegar al **80 %** le
  avisa (una vez por mes). Al llegar al **100 %** deja de generar textos nuevos y le avisa. Las
  publicaciones con texto ya validado siguen su curso. Hay además un tope diario del 25 % del mensual.

Recuerde que la IA puede equivocarse: **usted es responsable de lo que se publica.**

Mientras ninguna red esté en modo real, los textos los produce un **simulador** (textos de prueba),
no Claude. Claude solo se usa cuando alguna red está en modo real y la clave está guardada (ver
`Puesta en marcha.md`).

---

## 20. Cuando algo sale mal: guía rápida

| Veo... | Haga esto |
|---|---|
| Una publicación en "Por aprobar" con el aviso "Necesita su aprobación de nuevo" | Léala de nuevo y apruébela. |
| "Vuelva a conectar Google Drive" | **Conexiones > Volver a conectar con Google**. |
| "Vuelva a conectar Facebook (o Instagram) en Composio" | Reconecte la cuenta en Composio y vuelva a elegirla en **Conexiones**. La red estaba pausada. |
| "No se pudo confirmar una publicación" | La app no sabe si salió y **no la reenvía sola**. Revise en la red y use el **Registro de errores**. Ver `Guia de mantenimiento.md`. |
| Cinta amarilla SIMULADOR | Es normal: ninguna red está en modo real todavía. |
| La app quedó en pausa sola | Mire la campana y el **Registro de errores**, corrija la causa y pulse **Reanudar**. |
| El panel no abre o abre una página en blanco | Ver `Puesta en marcha.md`, paso 0, y `Guia de mantenimiento.md`. |

Para todo lo demás, consulte `Guia de mantenimiento.md`.

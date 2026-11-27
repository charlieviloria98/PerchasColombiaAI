# Aprobar sus publicaciones (guía para el dueño)

**Idea en una frase:** nada se publica sin que usted lo apruebe. Cada publicación espera su visto
bueno en la pantalla **Por aprobar**; si llega la hora y no la aprobó, el programa **no la publica**.

Esto vale también en modo **SIMULADOR**: así puede practicar el trámite sin riesgo.

## Dónde está

En el menú de la izquierda, en el grupo «Hoy», entre «Dashboard» y «Calendario»: **Por aprobar**.
Si hay publicaciones esperando, verá un círculo con el número. También le llega un aviso (campana)
cuando el programa prepara una publicación nueva.

## Cómo aprobar

1. Abra **Por aprobar**. Cada tarjeta es una publicación (un archivo y una hora). Arriba de la
   tarjeta hay una pestaña por red (Facebook, Instagram, TikTok, WhatsApp).
2. En cada pestaña verá:
   - la **vista previa** del archivo (foto o video) para esa red;
   - el **texto** exacto que se publicaría, con sus hashtags;
   - la **hora programada**, la campaña y la promoción (si tiene);
   - «**Por qué se eligió este contenido**» (plegado): la explicación del programa.
3. Pulse **Aprobar** en la red que quiera publicar. Si todas las redes de la tarjeta están bien,
   use **Aprobar las N redes**.
4. Listo: la publicación pasa a «Programado» y saldrá sola a su hora.

Cada red se aprueba por separado. Al aprobar, el programa guarda una «huella» de lo que usted vio
(archivo, texto, red, hora y promoción). Si usted aprueba algo que cambió un segundo antes, el
programa se lo dice y no lo aprueba: vuelva a revisarlo.

## Cómo rechazar

Pulse **Rechazar**. Puede escribir un motivo (opcional). La publicación no saldrá en esa red y su
archivo original en Drive no se toca.

## Cómo corregir el texto

1. Pulse **Editar texto**, cambie el texto y pulse **Guardar texto**.
2. El programa **revisa el texto antes de guardarlo**: no deja pasar precios, descuentos, promesas
   ni datos que no estén autorizados. Si lo rechaza, le explica por qué, **no guarda nada** y usted
   puede corregirlo.
3. Editar **no aprueba**: después de guardar, pulse **Aprobar**. Si ya había aprobado y luego edita,
   la publicación vuelve a «Por aprobar» y hay que aprobarla de nuevo.

## Qué pasa si no aprueba a tiempo

- Si llega la hora y la publicación sigue sin aprobar, el programa la **omite** («sin aprobación del
  dueño»), no la publica y le avisa. Nunca publica «por si acaso».
- Para que usted tenga tiempo, el programa prepara cada publicación **con anticipación** (la franja
  de la tarde se prepara a la mañana, y la de la mañana siguiente por la tarde).
- Si el computador estuvo apagado y quedan publicaciones viejas sin aprobar, también se omiten al
  encender. Las que usted ya había aprobado se manejan como siempre (salen como máximo una de
  inmediato y el resto se reparte en las siguientes franjas).

## Si algo cambia después de aprobar

Justo antes de publicar, el programa revisa otra vez. Si cambió el **texto**, el **archivo** o la
**promoción** desde que usted aprobó, la publicación **vuelve a «Por aprobar»**, le avisa y no se
publica hasta que la apruebe de nuevo. Si la promoción ya venció, la publicación se omite con ese
motivo (aprobarla otra vez no lo arreglaría).

## WhatsApp y TikTok (asistidos)

Estas redes no se publican solas: usted publica desde el celular. Al **aprobar**, el programa deja
el paquete (archivo y texto) en la carpeta de Drive **«Para WhatsApp»** o **«Para TikTok»**, y solo
después de aprobar. Si la carpeta de Drive todavía no está conectada, el programa se lo dice y usted
puede copiar el texto desde la pantalla.

**El paquete es el de lo que usted aprobó (F-01).** Se identifica por la «huella» aprobada: si usted
edita el texto y vuelve a aprobar, el archivo y el `.txt` anteriores se mandan a la **papelera de
Drive** y se deja el paquete nuevo. Si rechaza la publicación, la edita o su aprobación deja de
valer, el paquete se retira de la carpeta (el mantenimiento también lo revisa cada rato). Un trabajo
ya entregado se conserva.

**No cuenta como publicación real (F-12).** Cuando llega la franja, el programa solo comprueba que el
paquete vigente esté en Drive y marca el trabajo como **«Listo para publicar a mano»**. Técnicamente
queda en el estado `PUBLICADO` con `external_id` que empieza por `asistido-` y etiqueta
`LISTO_PARA_PUBLICAR_A_MANO`; no se publicó nada en la red. El panel debe mostrar ese texto, no
«Publicado».

## ¿Se puede apagar la aprobación?

Está **activa por defecto y sin fecha de fin**. Solo usted puede desactivarla, y únicamente con el
**código de confirmación** de 6 dígitos. Cada intento queda registrado (también los que fallan).
Mientras ese código no esté disponible en esta versión, la aprobación **no se puede desactivar**.

## Código de confirmación: límites y probabilidad de acierto (F-03, F-08)

- 6 dígitos (10^6 combinaciones), un solo uso, vigencia de 120 s, ligado a la sesión que lo pidió
  (otra sesión no lo puede usar) y a una sola acción.
- 3 intentos por código; 5 fallos en 10 min bloquean 15 min; **10 fallos en 24 h bloquean los
  códigos hasta que usted cierre y vuelva a abrir la app desde el lanzador**. Desde el 3.er fallo la
  consola del lanzador muestra una alerta y el panel recibe un aviso CRITICO (sin el código).
- Probabilidad de que un atacante con una sesión del panel acierte: cada bloqueo le da como mucho
  10 intentos (10 / 10^6 = 0,001 %). Peor caso, usted reinicia a diario: 30 x 10 = 300 intentos al
  mes = **0,03 % al mes** (objetivo < 0,1 %). Si no reinicia, el total acumulado no pasa de 10
  intentos. Sus propios errores también cuentan.
- También exigen código (F-10): guardar o cambiar la clave de Composio y las credenciales de Google
  (`guardar_credenciales`) y cambiar las cuentas o páginas de destino de Composio
  (`cambiar_cuenta_publicacion`), además de desconectar. No se exige en los ajustes de IA,
  presupuesto ni reglas de prioridad: no sacan nada del equipo ni cambian a dónde se publica, y el
  modelo de amenazas los cubre con la aprobación por publicación (decisión del corrector; la clave
  de IA la gestiona `/api/ai/credentials`). La carpeta raíz y el documento maestro de Drive tampoco
  (la auditoría no lo pide; solo leen y un cambio no publica por sí mismo).
- `POST /api/approvals/{id}/approve` exige la `huella` (F-06).

## Todo queda registrado

Cada vez que usted aprueba, rechaza o edita, el programa anota quién (su sesión), cuándo y la
«huella» del contenido, en un registro que no se puede alterar sin que el programa lo detecte.

## Para quien instala (técnico)

- La migración `0008` convierte lo que estaba programado y sin aprobar en «Por aprobar».
- El enchufe de la API es `install_approvals(app)` (`app/approvals/wiring.py`), igual que
  `install_planning`. El motor ya aplica la regla por sí mismo.
- Detalles del motor: `docs/motor-automatizacion.md`, sección «Aprobación del dueño».

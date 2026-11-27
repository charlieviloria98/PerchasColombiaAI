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

## ¿Se puede apagar la aprobación?

Está **activa por defecto y sin fecha de fin**. Solo usted puede desactivarla, y únicamente con el
**código de confirmación** de 4 dígitos. Cada intento queda registrado (también los que fallan).
Mientras ese código no esté disponible en esta versión, la aprobación **no se puede desactivar**.

## Todo queda registrado

Cada vez que usted aprueba, rechaza o edita, el programa anota quién (su sesión), cuándo y la
«huella» del contenido, en un registro que no se puede alterar sin que el programa lo detecte.

## Para quien instala (técnico)

- La migración `0008` convierte lo que estaba programado y sin aprobar en «Por aprobar».
- El enchufe de la API es `install_approvals(app)` (`app/approvals/wiring.py`), igual que
  `install_planning`. El motor ya aplica la regla por sí mismo.
- Detalles del motor: `docs/motor-automatizacion.md`, sección «Aprobación del dueño».

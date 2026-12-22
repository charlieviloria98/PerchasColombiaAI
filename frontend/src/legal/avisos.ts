/**
 * Avisos legales para mostrar en el panel de REDXORIA (P-29). Fuente: docs/legal/avisos-en-la-app.md
 * (BORRADOR: requiere revisión de un abogado colombiano antes de publicarse).
 */
export const AVISO_COMPOSIO = {
  title: 'Antes de conectar Composio',
  intro:
    'Composio es un servicio de un tercero, con servidores fuera de Colombia, que guarda el acceso a su Instagram y a su página de Facebook para poder publicar por usted. Además:',
  points: [
    'Conserva un registro de cada acción por hasta 1 año, con el texto de la publicación y el nombre del archivo.',
    'Las fotos y videos quedan en un almacenamiento temporal (unas 24 horas) para que las redes los lean.',
    'REDXORIA nunca envía datos de sus compradores ni claves.',
    'Usted puede revocar el acceso en cualquier momento: elimine la clave de API en Composio y desconecte las cuentas allí y en Instagram y Facebook.',
  ],
  checkbox: 'Entiendo y acepto que Composio guarda estos datos.',
};

export const AVISO_GOOGLE = {
  title: 'Conectar Google Drive y Calendar',
  text: 'REDXORIA pedirá permiso para: leer sus fotos, videos y el documento maestro; crear carpetas propias; y, si usted lo elige, escribir solo en el calendario «REDXORIA – Publicaciones». No puede ver su correo ni su calendario personal. La conexión se guarda cifrada en el servidor de REDXORIA (Railway, fuera de Colombia). Puede retirarla en cualquier momento desde su cuenta de Google (Seguridad, Acceso de terceros) y desde el panel.',
};

export const AVISO_IA =
  'La IA (Claude) puede equivocarse o inventar datos. Revise el texto, los precios y las condiciones antes de aprobar. Usted es responsable de lo que se publica. No escriba datos de sus compradores en este campo: se envía a un proveedor externo (Anthropic, fuera de Colombia).';

export const AVISO_RESPALDOS = {
  title: 'Respaldos cifrados',
  text: 'El respaldo queda cifrado con su frase de paso. La app no la guarda: si la olvida, no se podrá recuperar. El respaldo no incluye claves ni permisos de conexión (Claude, Composio, Google); tras restaurar deberá volver a conectarlos. Tampoco incluye las canciones de la música de fondo: guarde aparte los archivos originales. Guarde el archivo en un lugar seguro.',
};

export const AVISO_PRIVACIDAD_PIE =
  'REDXORIA no recoge datos de los compradores de su negocio; solo guarda el correo y el nombre de quienes tienen acceso. Los datos de cada negocio se guardan por separado, en servidores fuera de Colombia, y los administradores de la plataforma pueden verlos para darle soporte (cada ingreso queda registrado; no pueden leer sus claves). Tratamiento de datos conforme a la Ley 1581 de 2012.';

export const AVISO_DRIVE =
  'No suba a la carpeta de contenido datos de sus compradores (nombres, teléfonos, cédulas, direcciones, chats). Evite fotos de personas sin su autorización.';

/** Aviso fijo de la página «Fuentes autorizadas» (ADR-025). Fuente: docs/legal/avisos-en-la-app.md §8. */
export const AVISO_FUENTES =
  'Use solo cuentas cuyo titular le dio permiso por escrito. REDXORIA lee una vez al día sus fotos y videos públicos por medio de un servicio externo (ScrapeCreators, a través de Composio), guarda una copia en su Google Drive y escribe un texto propio. REDXORIA no da crédito a la fuente en las publicaciones, y nada sale solo: todo lo que se trae pasa primero por «Por aprobar». Antes de aprobar, revise que las personas que aparecen estén de acuerdo y que no haya menores de edad sin permiso de sus padres. Si el titular retira el permiso, quite la fuente, borre las copias de la carpeta «Fuentes autorizadas» de Drive y elimine de las redes lo que ya se publicó.';

export const RUTA_PRIVACIDAD = '/privacidad';

/** Multicliente: junto a «Crear cliente» (solo lo ve el administrador). */
export const AVISO_CREAR_CLIENTE =
  'Antes de crear un negocio cliente, acuerde con él por escrito las condiciones del servicio y envíele los términos de uso y la política de privacidad. Explíquele que: sus datos quedarán guardados en servidores de Railway y Vercel, fuera de Colombia, separados de los demás negocios; usted podrá entrar a su panel para configurarlo y darle soporte; sus textos se redactarán con la cuenta de REDXORIA en Claude (Anthropic) salvo que registre su propia clave; y deberá conectar su propia cuenta de Google y su propio Composio. Registre solo correos de personas que ya fueron informadas.';

/** Multicliente: en «Conexiones» cuando se ve un negocio cliente (no REDXORIA). */
export const AVISO_CONEXIONES_CLIENTE =
  'Estas conexiones son de este negocio y solo se usan para él. La inteligencia artificial usa la cuenta de REDXORIA, salvo que el negocio registre su propia clave.';

/** Borrar un negocio cliente: lo que se borra y lo que NO (en el diálogo de confirmación). */
export const AVISO_BORRAR_CLIENTE =
  'Se borran para siempre, en el servidor donde funciona REDXORIA: su base de datos (publicaciones, aprobaciones, historial y ajustes), sus respaldos guardados en REDXORIA, sus imágenes, videos y canciones, sus registros, sus conexiones y claves (Google, Composio y su clave de Claude si tenía una) y el acceso de todas sus personas. No se puede deshacer. No se borra lo que está fuera de REDXORIA: lo ya publicado en sus redes, lo que haya en su Google Drive (carpetas creadas por REDXORIA y respaldos que guardó allí) o en otra carpeta, sus cuentas conectadas en Composio ni el permiso que dio a REDXORIA en su cuenta de Google (puede quitarlo en la sección «Seguridad» de su cuenta de Google). En la auditoría de la plataforma queda la constancia del borrado con el número del cliente y cuántas personas tenía, sin su nombre ni correos. Los respaldos de la plataforma hechos antes de este borrado todavía tienen su nombre y los correos de sus personas hasta que usted los borre. Después, avísele por escrito al negocio qué se borró y qué debe hacer él.';

/** Música de fondo de los videos (Por aprobar). Fuente: docs/legal/avisos-en-la-app.md §11. */
export const AVISO_MUSICA =
  'Use solo canciones que tenga derecho a usar en publicidad: música propia o con una licencia que permita ponerla en videos comerciales para redes. Comprar o descargar una canción no da ese derecho, y si dice «libre de derechos», lea antes su licencia. Usted responde por esos permisos. Las redes pueden silenciar o bajar el video y suspender la cuenta. La canción se guarda en el servidor donde funciona REDXORIA, no entra en los respaldos y solo se comparte dentro del video que usted apruebe. Puede quitarla de la biblioteca cuando quiera; los videos que ya la tienen no cambian.';

/**
 * Pantalla de inicio de sesión (pendiente de usar por desarrollo). Fuente: docs/legal/avisos-en-la-app.md §12.
 * Casilla obligatoria antes de «Continuar con Google»; hay que registrar la versión aceptada y la fecha.
 */
export const LEGAL_VERSION = 'v0.9-borrador-2026-12-21';

export const AVISO_LOGIN = {
  title: 'Antes de entrar',
  text: 'REDXORIA guarda su correo, su nombre y su último acceso para saber quién entra, en servidores fuera de Colombia (Railway y Vercel). Usa dos cookies técnicas de sesión y ninguna de publicidad. El inicio de sesión con Google no da acceso a su Gmail ni a su Drive.',
  checkbox: 'Acepto los Términos de uso y la Política de privacidad de REDXORIA.',
};

/** Aviso fijo en la pantalla de administración al registrar usuarios (solo administrador). */
export const AVISO_CREAR_USUARIO =
  'Antes de registrar un correo, informe a la persona que tendrá acceso a REDXORIA, qué datos suyos se guardan (correo, nombre, último acceso y su actividad), que se guardan en servidores fuera de Colombia y dónde está la política de privacidad. Si deja de trabajar en el negocio, borre su acceso.';

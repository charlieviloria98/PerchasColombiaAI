/**
 * Avisos legales para mostrar en el panel (P-29). Fuente: docs/legal/avisos-en-la-app.md
 * (BORRADOR: requiere revisión de un abogado colombiano antes de publicarse).
 */
export const AVISO_COMPOSIO = {
  title: 'Antes de conectar Composio',
  intro:
    'Composio es un servicio de un tercero, con servidores fuera de Colombia, que guarda el acceso a su Instagram y a su página de Facebook para poder publicar por usted. Además:',
  points: [
    'Conserva un registro de cada acción por hasta 1 año, con el texto de la publicación y el nombre del archivo.',
    'Las fotos y videos quedan en un almacenamiento temporal (unas 24 horas) para que las redes los lean.',
    'Perchas nunca envía datos de clientes ni claves.',
    'Usted puede revocar el acceso en cualquier momento: elimine la clave de API en Composio y desconecte las cuentas allí y en Instagram y Facebook.',
  ],
  checkbox: 'Entiendo y acepto que Composio guarda estos datos.',
};

export const AVISO_GOOGLE = {
  title: 'Conectar Google Drive y Calendar',
  text: 'Perchas pedirá permiso para: leer sus fotos, videos y el documento maestro; crear carpetas propias; y, si usted lo elige, escribir solo en el calendario «Perchas – Publicaciones». No puede ver su correo ni su calendario personal. La conexión se guarda cifrada en este computador. Puede retirarla en cualquier momento desde su cuenta de Google (Seguridad, Acceso de terceros) y desde el panel.',
};

export const AVISO_IA =
  'La IA (Claude) puede equivocarse o inventar datos. Revise el texto, los precios y las condiciones antes de aprobar. Usted es responsable de lo que se publica. No escriba datos de clientes en este campo: se envía a un proveedor externo (Anthropic).';

export const AVISO_RESPALDOS = {
  title: 'Respaldos cifrados',
  text: 'El respaldo queda cifrado con su frase de paso. La app no la guarda: si la olvida, no se podrá recuperar. El respaldo no incluye claves ni permisos de conexión (Claude, Composio, Google); tras restaurar deberá volver a conectarlos. Guarde el archivo en un lugar seguro.',
};

export const AVISO_PRIVACIDAD_PIE =
  'Perchas no recoge datos de los compradores de su negocio; solo guarda el correo y el nombre de quienes tienen acceso. Tratamiento de datos conforme a la Ley 1581 de 2012.';

export const AVISO_DRIVE =
  'No suba a la carpeta de contenido datos de clientes (nombres, teléfonos, cédulas, direcciones, chats). Evite fotos de personas sin su autorización.';

/** Aviso fijo de la página «Fuentes autorizadas» (ADR-025). Fuente: docs/legal/avisos-en-la-app.md §8. */
export const AVISO_FUENTES =
  'Use solo cuentas cuyo titular le dio permiso por escrito. Perchas lee una vez al día sus fotos y videos públicos por medio de un servicio externo (ScrapeCreators, a través de Composio), guarda una copia en su Google Drive y escribe un texto propio. Perchas no da crédito a la fuente en las publicaciones, y nada sale solo: todo lo que se trae pasa primero por «Por aprobar». Antes de aprobar, revise que las personas que aparecen estén de acuerdo y que no haya menores de edad sin permiso de sus padres. Si el titular retira el permiso, quite la fuente, borre las copias de la carpeta «Fuentes autorizadas» de Drive y elimine de las redes lo que ya se publicó.';

export const RUTA_PRIVACIDAD = '/privacidad';

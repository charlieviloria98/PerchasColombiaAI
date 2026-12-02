/**
 * Fuentes autorizadas (ADR-025): cuentas de terceros que dieron permiso para usar su contenido.
 * Contrato: backend `/api/fuentes` (Diseno Fuentes autorizadas, sección 6). Alta y subida del
 * presupuesto piden código F7-04 (se maneja con `useCodeGate`).
 */
import { api } from './client';

/** Igual que el backend: las redes viajan en minúsculas (schemas/fuentes.py). */
export type FuenteRed = 'instagram' | 'facebook' | 'tiktok';
export type FuenteEstado = 'ACTIVA' | 'PAUSADA' | 'ELIMINADA';
export type DestinoRed = 'instagram' | 'facebook' | 'tiktok' | 'whatsapp';

export const FUENTE_ENDPOINT = '/api/fuentes';
export const DECLARACION_VERSION = 'v1';
/**
 * Texto de la declaración v1 (BORRADOR para revisión legal; fuente: docs/legal/avisos-en-la-app.md §8).
 * Si este texto cambia después de registrar fuentes reales, hay que subir DECLARACION_VERSION
 * (y el backend) para saber qué texto aceptó el dueño en cada alta.
 */
export const PERMISO_TEXTO =
  'Declaro que el titular de esta cuenta me dio permiso por escrito (guardo el mensaje) para que Perchas copie sus fotos y videos públicos, los guarde en mi Google Drive y los publique en las redes de Perchas con texto propio y sin mencionarlo. Sé que puede retirar ese permiso cuando quiera y que entonces debo quitar la fuente y lo que ya se publicó.';

export const FUENTE_RED_LABELS: Record<FuenteRed, string> = { instagram: 'Instagram', facebook: 'Facebook', tiktok: 'TikTok' };
export const DESTINO_LABELS: Record<DestinoRed, string> = {
  instagram: 'Instagram',
  facebook: 'Facebook',
  tiktok: 'TikTok',
  whatsapp: 'WhatsApp asistido',
};
/** Categorías de contenido (coinciden con ContentCategoryKey del backend). */
export const FUENTE_CATEGORIAS: Record<string, string> = {
  bordados: 'Bordados',
  estampados: 'Estampados',
  dotaciones: 'Dotaciones',
  camisas_polos: 'Camisas y polos',
};

export interface FuenteContadores {
  descargadas: number;
  pendientes_aprobacion: number;
  publicadas: number;
  descartadas: number;
}

export interface Fuente {
  id: number;
  red: FuenteRed;
  cuenta: string;
  etiqueta?: string | null;
  estado: FuenteEstado;
  motivo_pausa?: string | null;
  permiso_otorgado_por: string;
  permiso_confirmado_en: string;
  categoria: string;
  redes_destino: string[];
  ultima_lectura_en?: string | null;
  ultimo_error?: string | null;
  contadores: FuenteContadores;
}

export type ConexionEstado =
  | 'SIN_CLAVE_COMPOSIO'
  | 'FALTA_SCRAPECREATORS'
  | 'CONEXION_INACTIVA'
  | 'VARIAS_CONEXIONES'
  | 'SALDO_AGOTADO'
  | 'FALTA_DRIVE'
  | 'OK'
  | 'NO_VERIFICADO';

export interface FuentesConexion {
  estado: ConexionEstado;
  mensaje?: string | null;
}

export interface FuentesPresupuesto {
  mes: string;
  gastado_usd: number;
  limite_usd: number;
  pausado: boolean;
}

export interface FuentesResumen {
  items: Fuente[];
  conexion: FuentesConexion;
  presupuesto: FuentesPresupuesto;
  proxima_lectura?: string | null;
  lectura_en_curso: boolean;
}

export interface NuevaFuente {
  red: FuenteRed;
  cuenta: string;
  permiso_otorgado_por: string;
  categoria: string;
  redes_destino: string[];
  importar_desde_dias: number;
}

export const fuentesApi = {
  /** Alta: `permiso_confirmado` siempre `true` (la casilla es obligatoria) y la declaración v1. */
  crear: (f: NuevaFuente, codigo?: string) =>
    api.post<Fuente>(FUENTE_ENDPOINT, {
      ...f,
      permiso_confirmado: true,
      declaracion_version: DECLARACION_VERSION,
      ...(codigo ? { codigo } : {}),
    }),
  cambiarEstado: (id: number, estado: 'ACTIVA' | 'PAUSADA') => api.patch<Fuente>(`${FUENTE_ENDPOINT}/${id}`, { estado }),
  quitar: (id: number, retirarPendientes: boolean) =>
    api.delete<unknown>(`${FUENTE_ENDPOINT}/${id}?retirar_pendientes=${retirarPendientes ? 'true' : 'false'}`),
  leerAhora: (id: number) => api.post<unknown>(`${FUENTE_ENDPOINT}/${id}/leer-ahora`),
  /** Subir el presupuesto pide código; bajarlo no. */
  guardarPresupuesto: (limite_usd: number, codigo?: string) =>
    api.put<unknown>(`${FUENTE_ENDPOINT}/config`, { presupuesto_mensual_usd: limite_usd, ...(codigo ? { codigo } : {}) }),
};

/**
 * Textos fijos de la conexión (sección 6 del diseño). Los cuatro últimos los redactó terminos-legales
 * (2026-12-01); si un estado no estuviera aquí, se usa el mensaje del programa.
 */
export const CONEXION_TEXTOS: Record<ConexionEstado, string> = {
  SIN_CLAVE_COMPOSIO: 'Falta la clave de Composio',
  FALTA_SCRAPECREATORS: 'Falta conectar ScrapeCreators en Composio',
  CONEXION_INACTIVA: 'La conexión de ScrapeCreators no está activa: reconéctela en Composio',
  VARIAS_CONEXIONES: 'Hay varias conexiones de ScrapeCreators: deje una sola',
  SALDO_AGOTADO: 'Se acabó el saldo de ScrapeCreators: Perchas dejó de leer las fuentes por el resto del mes. Recargue el saldo en ScrapeCreators antes de que empiece el próximo',
  FALTA_DRIVE: 'Falta conectar Google Drive o elegir la carpeta raíz, donde se guardan las copias. Hágalo en «Conexiones»',
  OK: 'Conexión lista: Perchas leerá las fuentes una vez al día',
  NO_VERIFICADO: 'Todavía no se ha comprobado la conexión. Perchas la revisará antes de la próxima lectura',
};

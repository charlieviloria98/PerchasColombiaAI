/** Tipos de la API del backend (contrato esperado por el panel, Fase 7a). */

export const PUBLICATION_STATUSES = [
  'pendiente',
  'pendiente_aprobacion',
  'programado',
  'procesando',
  'publicado',
  'fallido',
  'reprogramado',
  'omitido',
] as const;
export type PublicationStatus = (typeof PUBLICATION_STATUSES)[number];

export const NETWORKS = ['instagram', 'facebook', 'tiktok', 'whatsapp'] as const;
export type NetworkId = (typeof NETWORKS)[number];

export const NETWORK_LABELS: Record<NetworkId, string> = {
  instagram: 'Instagram',
  facebook: 'Facebook',
  tiktok: 'TikTok',
  whatsapp: 'WhatsApp asistido',
};

export type ServiceId = 'drive' | 'claude' | 'facebook' | 'instagram' | 'tiktok' | 'whatsapp' | 'motor';

export const SERVICE_LABELS: Record<ServiceId, string> = {
  drive: 'Google Drive',
  claude: 'IA Claude',
  facebook: 'Facebook',
  instagram: 'Instagram',
  tiktok: 'TikTok',
  whatsapp: 'WhatsApp asistido',
  motor: 'Motor de automatización',
};

export type HealthState = 'funcionando' | 'avisos' | 'sin_conexion' | 'sin_configurar' | 'verificando';

/** GET /health */
export interface HealthResponse {
  status: 'ok' | 'degradado';
  version: string;
  server_time: string;
  timezone: string;
  database: { status: 'ok' | 'error'; journal_mode?: string | null };
}

/** GET /api/settings */
export interface Settings {
  modo_real: boolean;
  zona_horaria?: string;
  version?: string;
  ultimo_respaldo?: string | null;
}

export interface ServiceStatus {
  id: ServiceId;
  estado: HealthState;
  simulado: boolean;
  detalle?: string | null;
  ultima_sincronizacion?: string | null;
}

/** GET /api/system/status */
export interface SystemStatus {
  servicios: ServiceStatus[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page?: number;
  page_size?: number;
}

export interface Post {
  id: string;
  titulo?: string | null;
  texto?: string | null;
  red: NetworkId;
  estado: PublicationStatus;
  programada_para?: string | null;
  publicada_en?: string | null;
  simulado: boolean;
  miniatura_url?: string | null;
  campana?: string | null;
  motivo?: string | null;
  /** Id externo del destino; empieza por `asistido-` cuando WhatsApp/TikTok quedó listo para publicar a mano (F-12). */
  external_id?: string | null;
}

/** GET /api/approvals (ADR-021): una publicación en una red, esperando la aprobación del dueño. */
export interface ApprovalItem {
  id: string;
  post_id: number;
  red: NetworkId;
  estado: string;
  titulo?: string | null;
  texto?: string | null;
  hashtags: string[];
  programada_para?: string | null;
  simulado: boolean;
  campana?: string | null;
  promocion?: string | null;
  motivo_eleccion?: string | null;
  motivo_pendiente?: string | null;
  /** Huella de lo que se ve en pantalla: al aprobar se envía para aprobar EXACTAMENTE eso. */
  huella: string;
  nombre_archivo?: string | null;
  tipo_archivo?: 'imagen' | 'video' | null;
  miniatura_url?: string | null;
  archivo_url?: string | null;
  asistida: boolean;
  carpeta_asistida?: string | null;
  /** Se puede elegir música de fondo (video con su copia preparada). */
  musica_disponible?: boolean;
  /** Canción de fondo ya puesta en el video de esta red. */
  musica?: MusicaAplicada | null;
}

export interface MusicaAplicada {
  cancion_id: string;
  nombre: string;
  /** Volumen de la canción, en %. */
  volumen: number;
  conservar_audio: boolean;
}

export interface ApprovalPackage {
  carpeta: string;
  entregado: boolean;
  detalle: string;
}

export interface ApproveResponse {
  id: string;
  estado: string;
  huella: string;
  paquete?: ApprovalPackage | null;
}

export interface ApprovalBatchResponse {
  resultados: { id: string; aprobada: boolean; estado?: string | null; error?: string | null }[];
  aprobadas: number;
}

export interface CommercialDate {
  fecha: string;
  nombre: string;
}

/** GET /api/calendar */
export interface CalendarResponse {
  items: Post[];
  fechas_comerciales: CommercialDate[];
}

export interface DashboardSummary {
  publicaciones_hoy: number;
  programadas_semana: number;
  fallidas_por_revisar: number;
  consumo_ia_mes_cop: number;
  presupuesto_publicidad_usado_cop: number;
  presupuesto_publicidad_semanal_cop: number;
  proximas: Post[];
  por_dia: { dia: string; publicadas: number }[];
}

export interface DriveFolder {
  id: string;
  nombre: string;
  ruta: string;
  archivos: number;
}
export interface DriveFile {
  id: string;
  nombre: string;
  tipo: string;
  ruta: string;
  ultimo_uso?: string | null;
  miniatura_url?: string | null;
}
export interface DriveStatus {
  ultima_sincronizacion?: string | null;
  sincronizando: boolean;
  progreso?: { revisados: number; total: number } | null;
}

export interface Campaign {
  id: string;
  nombre: string;
  inicia: string;
  termina: string;
  redes: NetworkId[];
  estado: 'borrador' | 'activa' | 'finalizada';
}

export interface Priority {
  categoria: string;
  peso: number;
}

export interface NetworkConnection {
  red: NetworkId;
  conectada: boolean;
  simulado: boolean;
  permisos?: string[];
  ultima_publicacion?: string | null;
  detalle?: string | null;
}

export interface Schedule {
  manana: string;
  tarde: string;
  zona_horaria: string;
}

export interface AutomationState {
  activa: boolean;
  motor: 'funcionando' | 'detenido' | 'error';
  en_cola: number;
  vencidas: number;
  proxima_publicacion?: string | null;
}

export interface ErrorLogEntry {
  id: string;
  gravedad: 'baja' | 'media' | 'alta';
  ocurrio_en: string;
  que_paso: string;
  que_hacer: string;
  revisado: boolean;
  reintentable: boolean;
}

export interface StatsResponse {
  por_red: { red: NetworkId; alcance: number; interacciones: number; clics: number }[];
  serie: { dia: string; instagram?: number; facebook?: number; tiktok?: number; whatsapp?: number }[];
}

export interface BackupInfo {
  id: string;
  creado_en: string;
  tamano_bytes: number;
  valido: boolean | null;
}

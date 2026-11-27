/**
 * Tipos exactos de los endpoints de la Fase 7b (backend/app/schemas/*.py) y un hook de mutación
 * común. Las pantallas importan de aquí para no repetir rutas.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from './client';
import { useToast } from '../components/ui/Toast';

/* ---------- Google ---------- */
export type GoogleState = 'sin_configurar' | 'sin_conectar' | 'conectada' | 'parcial' | 'requiere_reconexion';
export interface GoogleStatus {
  configurada: boolean;
  conectada: boolean;
  estado: GoogleState;
  permisos: { drive_lectura: boolean; drive_archivos: boolean; calendario: boolean };
  calendario_solicitado: boolean;
  funciones_no_disponibles: string[];
  conectada_en?: string | null;
  mensaje?: string | null;
}
export interface GoogleStart {
  url: string;
  expira_en_segundos: number;
}
export interface GoogleDisconnect {
  desconectada: boolean;
  revocada_en_google: boolean;
  aviso?: string | null;
}

/* ---------- Drive ---------- */
export interface DriveBrowseFolder {
  id: string;
  nombre: string;
  ruta: string;
  archivos: number;
  tipo?: 'carpeta' | 'documento' | null;
}
export interface DriveRoot {
  id?: string | null;
  nombre?: string | null;
  elegida_en?: string | null;
}
export interface CategoryMap {
  items: Record<string, string>;
}

/* ---------- Documento maestro ---------- */
export interface MasterDocSource {
  id?: string | null;
  nombre?: string | null;
}
export interface MasterDocSectionDiff {
  seccion: string;
  titulo: string;
  antes: string[];
  despues: string[];
  diferencias: string[];
}
export interface MasterDocChanges {
  pendiente?: {
    version: string;
    leida_en?: string | null;
    modificado_por?: unknown;
    cambios: MasterDocSectionDiff[];
  } | null;
  permisos: { estado?: string; editores?: string[]; publico?: boolean; alertas?: string[]; revisado_en?: string | null };
  editores_autorizados?: string[] | null;
  ultimo_modificador?: unknown;
}
export interface MasterDocSync {
  resultado: 'sin_cambios' | 'aplicada' | 'pendiente_aprobacion' | 'invalida' | 'rechazada_antes';
  version?: string | null;
  errores: string[];
  cambios_sensibles: string[];
}

/* ---------- Composio ---------- */
export type ComposioNetwork = 'FACEBOOK' | 'INSTAGRAM';
export interface ComposioStatus {
  configurada: boolean;
  alcanzable?: boolean | null;
  version_herramientas: string;
  redes: {
    red: ComposioNetwork;
    elegida: boolean;
    cuenta_id?: string | null;
    destino_id?: string | null;
    estado: string;
    pausada_por_cuenta?: string | null;
  }[];
}
export interface ComposioAccounts {
  cuentas: {
    id: string;
    red: ComposioNetwork;
    estado: string;
    activa: boolean;
    etiqueta: string;
    destinos: { id: string; nombre: string }[];
  }[];
}

/* ---------- Analítica ---------- */
export interface MetricGroup {
  clave: string;
  publicaciones: number;
  con_datos: number;
  tasa_interaccion: number | null;
  [metric: string]: string | number | null;
}
export interface MetricsResponse {
  periodo: { tipo: string; etiqueta: string; inicio: string; fin: string };
  por: string;
  grupos: MetricGroup[];
  totales: Record<string, number | null | string>;
  anterior: { etiqueta: string; totales: Record<string, number | null | string> };
  comparacion: Record<string, number | null>;
  simulado: boolean;
}
export interface Recommendation {
  titulo: string;
  propuesta: string;
  datos_de_soporte: { metrica: string; observacion: string }[];
  confianza: 'baja' | 'media' | 'alta';
  limitaciones: string;
}
export interface RecommendationsResponse {
  id?: number | null;
  estado: 'ok' | 'sin_muestra' | 'tope_ia' | 'error_ia' | 'sin_generar';
  mensaje: string;
  generado_en?: string | null;
  periodo?: string | null;
  muestra: number;
  muestra_minima: number;
  simulado: boolean;
  aviso: string;
  recomendaciones: Recommendation[];
  descartadas: number;
}
export interface Proposal {
  id: number;
  tipo: 'peso' | 'presupuesto';
  objetivo: string;
  descripcion: string;
  actual?: number | null;
  propuesto: number;
  rango?: number[] | null;
  estado: 'propuesta' | 'aceptada' | 'rechazada' | 'invalida';
  motivo: string;
  soporte: Record<string, unknown>;
  confianza: 'baja' | 'media' | 'alta';
  creada_en: string;
  decidida_en?: string | null;
}
export interface Report {
  id: number;
  tipo: 'semanal' | 'mensual';
  periodo: string;
  creado_en: string;
}
export interface ReportDetail extends Report {
  contenido: { resumen?: string[]; aviso?: string; simulado?: boolean; [k: string]: unknown };
}

/* ---------- Otros ---------- */
export interface Backup {
  id: number;
  creado_en: string;
  tamano_bytes: number;
  valido: boolean | null;
}
export interface BackupValidation {
  id: number;
  valido: boolean;
  verificacion: 'huella' | 'completa';
  problemas: string[];
  avisos: string[];
}
export interface RestoreResult {
  restaurado: boolean;
  automatizacion: 'pausada';
  respaldo_previo_id: number | null;
  trabajos_omitidos: number;
  avisos: string[];
}
export interface Competitor {
  id: number;
  nombre: string;
  enlace?: string | null;
  nota?: string | null;
  red?: 'facebook' | 'instagram' | 'tiktok' | 'whatsapp' | null;
  origen: 'manual' | 'sugerido_ia';
}
export interface AppNotification {
  id: number;
  nivel: 'info' | 'advertencia' | 'error' | 'critica';
  titulo: string;
  mensaje: string;
  creada_en: string;
  leida: boolean;
  entidad?: string | null;
}
export interface Budget {
  semanal_cop: number;
  usado_cop: number;
}

/** Mutación con avisos en español. Invalida las consultas cuyas claves empiecen por `invalidate`. */
export function useAction<TVars, TRes = unknown>(opts: {
  run: (vars: TVars) => Promise<TRes>;
  invalidate?: string[];
  okTitle?: string;
  okMessage?: string | ((res: TRes) => string | undefined);
  errorTitle: string;
  onDone?: (res: TRes) => void;
}) {
  const toast = useToast();
  const qc = useQueryClient();
  return useMutation<TRes, Error, TVars>({
    mutationFn: opts.run,
    onSuccess: (res) => {
      if (opts.okTitle) {
        const m = typeof opts.okMessage === 'function' ? opts.okMessage(res) : opts.okMessage;
        toast.push({ tone: 'exito', title: opts.okTitle, message: m });
      }
      (opts.invalidate ?? []).forEach((k) => void qc.invalidateQueries({ queryKey: [k] }));
      opts.onDone?.(res);
    },
    onError: (err) => toast.push({ tone: 'error', title: opts.errorTitle, message: userMessage(err) }),
  });
}

export { api };

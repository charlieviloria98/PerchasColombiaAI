/**
 * Modo real por red (ADR-024). ÚNICO módulo que conoce las rutas.
 * El panel NUNCA activa el modo real: solo lo muestra y permite volver a simulador.
 */
import { useResource } from './hooks';
import { api } from './client';
import { NETWORKS, NETWORK_LABELS } from './types';
import type { NetworkId } from './types';

export const REAL_MODE_PATH = '/api/real-mode';

export interface RealModeNetwork {
  activo: boolean;
  activado_en?: string | null;
}
export interface RealModeState {
  redes: Partial<Record<NetworkId, RealModeNetwork>>;
}

export const realModeApi = {
  deactivate: (red: NetworkId) => api.post<RealModeState | undefined>(`${REAL_MODE_PATH}/${red}/deactivate`, {}),
};

export function useRealMode() {
  return useResource<RealModeState>('real-mode', REAL_MODE_PATH, undefined, { refetchInterval: 30_000 });
}

export interface RealModeSummary {
  /** `false` mientras no se sabe (carga o la ruta no existe todavía). */
  known: boolean;
  simuladas: NetworkId[];
  reales: NetworkId[];
}

export function summarizeRealMode(data: RealModeState | undefined): RealModeSummary {
  if (!data || typeof data.redes !== 'object' || data.redes === null) return { known: false, simuladas: [], reales: [] };
  const reales = NETWORKS.filter((n) => data.redes[n]?.activo === true);
  const simuladas = NETWORKS.filter((n) => data.redes[n]?.activo !== true);
  return { known: true, simuladas, reales };
}

export const labelsOf = (nets: NetworkId[]): string => nets.map((n) => NETWORK_LABELS[n]).join(', ');

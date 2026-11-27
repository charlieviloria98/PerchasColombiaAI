import { QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseQueryResult } from '@tanstack/react-query';
import { ApiError, api } from './client';
import type { QueryValue } from './client';
import type {
  AutomationState,
  HealthResponse,
  Settings,
  SystemStatus,
} from './types';


export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: false,
        // Los errores 4xx (401, 404...) no mejoran reintentando.
        retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 1,
      },
    },
  });
}

/** Lista genérica de un recurso GET. Cada pantalla define su ruta y sus tipos. */
export function useResource<T>(
  key: string,
  path: string,
  query?: Record<string, QueryValue>,
  opts?: { enabled?: boolean; refetchInterval?: number },
): UseQueryResult<T, Error> {
  return useQuery<T, Error>({
    queryKey: [key, path, query ?? {}],
    queryFn: () => api.get<T>(path, query),
    enabled: opts?.enabled ?? true,
    refetchInterval: opts?.refetchInterval,
  });
}

export function useHealth() {
  return useResource<HealthResponse>('health', '/api/health', undefined, { refetchInterval: 30_000 });
}

export function useSettings() {
  return useResource<Settings>('settings', '/api/settings');
}

/** Estado por servicio para los indicadores de la barra superior. */
export function useSystemStatus() {
  return useResource<SystemStatus>('system-status', '/api/system/status', undefined, {
    refetchInterval: 30_000,
  });
}

export function useAutomation() {
  return useResource<AutomationState>('automation', '/api/automation', undefined, { refetchInterval: 15_000 });
}

/** Pausa o reanuda toda la automatización. */
export function useAutomationToggle() {
  const qc = useQueryClient();
  return useMutation<AutomationState, Error, 'pause' | 'resume' | { action: 'pause' | 'resume'; codigo?: string }>({
    mutationFn: (arg) => {
      const { action, codigo } = typeof arg === 'string' ? { action: arg, codigo: undefined } : arg;
      // El backend exige confirmacion:true; al reanudar también el código de F7-04 si está instalado.
      return api.post<AutomationState>(`/api/automation/${action}`, { confirmacion: true, ...(codigo ? { codigo } : {}) });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['automation'] });
      void qc.invalidateQueries({ queryKey: ['system-status'] });
    },
  });
}

/**
 * `true` cuando el panel debe mostrar la cinta SIMULADOR: el backend dice
 * modo_real=false, o no se pudo saber (se asume simulador por seguridad).
 */
export function useIsSimulator(): boolean {
  const q = useSettings();
  return q.data?.modo_real !== true;
}

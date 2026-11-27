/** Hooks de la aprobación por publicación (ADR-021): lista, contador y acciones del dueño. */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import { useResource } from './hooks';
import type { ApprovalBatchResponse, ApprovalItem, ApproveResponse, Page } from './types';

export const APPROVALS_ENDPOINT = '/api/approvals';

/** Publicaciones pendientes de aprobar (se refresca sola cada 30 s). */
export function useApprovals() {
  return useResource<Page<ApprovalItem>>('approvals', APPROVALS_ENDPOINT, { page_size: 100 }, { refetchInterval: 30_000 });
}

/** Contador para la navegación. Si el servicio aún no existe (404) simplemente no hay contador. */
export function usePendingApprovalCount(): number {
  const q = useResource<{ pendientes: number }>('approvals-count', `${APPROVALS_ENDPOINT}/count`, undefined, {
    refetchInterval: 30_000,
  });
  return q.data?.pendientes ?? 0;
}

function useRefreshApprovals() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ['approvals'] });
    void qc.invalidateQueries({ queryKey: ['approvals-count'] });
    void qc.invalidateQueries({ queryKey: ['automation'] });
  };
}

const path = (id: string, tail: string) => `${APPROVALS_ENDPOINT}/${encodeURIComponent(id)}/${tail}`;

/** Aprueba lo que el dueño vio (con su huella). Si el contenido cambió, el servidor responde 409. */
export function useApprove() {
  const refresh = useRefreshApprovals();
  return useMutation<ApproveResponse, Error, { id: string; huella: string }>({
    mutationFn: ({ id, huella }) => api.post<ApproveResponse>(path(id, 'approve'), { huella }),
    onSettled: refresh,
  });
}

export function useReject() {
  const refresh = useRefreshApprovals();
  return useMutation<{ id: string; estado: string }, Error, { id: string; motivo?: string }>({
    mutationFn: ({ id, motivo }) => api.post(path(id, 'reject'), motivo?.trim() ? { motivo: motivo.trim() } : {}),
    onSettled: refresh,
  });
}

/** Edita el texto de una red. El servidor lo pasa por el validador y devuelve las razones si lo rechaza. */
export function useEditApprovalText() {
  const refresh = useRefreshApprovals();
  return useMutation<{ item: ApprovalItem; mensaje: string }, Error, { id: string; texto: string }>({
    mutationFn: ({ id, texto }) => api.put(path(id, 'text'), { texto }),
    onSettled: refresh,
  });
}

/** Aprueba varias redes a la vez, SIEMPRE cada una con su propia huella. */
export function useApproveBatch() {
  const refresh = useRefreshApprovals();
  return useMutation<ApprovalBatchResponse, Error, { id: string; huella: string }[]>({
    mutationFn: (items) => api.post<ApprovalBatchResponse>(`${APPROVALS_ENDPOINT}/approve-batch`, { items }),
    onSettled: refresh,
  });
}

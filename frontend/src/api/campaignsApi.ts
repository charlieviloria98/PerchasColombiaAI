/** Campañas y promociones (backend/app/schemas/campaigns.py). */
import { api } from './client';

export const CAMPAIGNS_PATH = '/api/campaigns';
export type CampaignState = 'borrador' | 'activa' | 'finalizada';

/** Transiciones que ofrece el panel (el backend solo rechaza activar una campaña ya vencida). */
export const CAMPAIGN_TRANSITIONS: Record<CampaignState, { to: CampaignState; label: string; danger?: boolean }[]> = {
  borrador: [{ to: 'activa', label: 'Activar' }],
  activa: [
    { to: 'borrador', label: 'Pausar' },
    { to: 'finalizada', label: 'Finalizar', danger: true },
  ],
  finalizada: [],
};

export interface Promotion {
  id: number;
  titulo: string;
  condiciones_autorizadas: string;
  vigente_desde: string;
  vigente_hasta: string;
  activa: boolean;
  vigente_ahora: boolean;
}
export interface PromotionInput {
  titulo: string;
  condiciones_autorizadas: string;
  vigente_desde: string;
  vigente_hasta: string;
  activa: boolean;
  porcentaje_descuento?: number | null;
  precio_cop?: number | null;
}

export const campaignsApi = {
  setState: (id: string | number, estado: CampaignState) => api.put(`${CAMPAIGNS_PATH}/${id}`, { estado }),
  promotions: (id: string | number) => `${CAMPAIGNS_PATH}/${id}/promotions`,
  createPromotion: (id: string | number, body: PromotionInput) => api.post<Promotion>(`${CAMPAIGNS_PATH}/${id}/promotions`, body),
  updatePromotion: (id: string | number, pid: number, body: PromotionInput) => api.put<Promotion>(`${CAMPAIGNS_PATH}/${id}/promotions/${pid}`, body),
  deletePromotion: (id: string | number, pid: number) => api.delete(`${CAMPAIGNS_PATH}/${id}/promotions/${pid}`),
};

/** Vencida: ya pasó su fecha de fin. */
export const isExpired = (p: Promotion, now = Date.now()): boolean => new Date(p.vigente_hasta).getTime() < now;

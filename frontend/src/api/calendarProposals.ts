/** Propuestas de campaña por fecha comercial (backend/app/schemas/calendar.py). Nunca incluyen descuentos. */
export const PROPOSALS_PATH = '/api/calendar/propuestas';
export interface CampaignProposal {
  clave: string;
  nombre: string;
  fecha: string;
  publicar_desde: string;
  anticipacion_dias: number;
  categorias_sugeridas: string[];
  verificada: boolean;
  nota: string;
}
export interface ProposalPage {
  items: CampaignProposal[];
  total: number;
}

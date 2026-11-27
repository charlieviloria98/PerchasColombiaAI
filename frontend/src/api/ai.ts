/**
 * Clave de la API de Claude (Anthropic). ÚNICO módulo que conoce las rutas.
 * La clave nunca se vuelve a leer: el programa solo dice si está configurada.
 */
import { api } from './client';

export const AI_CREDENTIALS_PATH = '/api/ai/credentials';

export interface AiCredentialsStatus {
  configurada: boolean;
  requiere_reinicio?: boolean;
}

export const aiCredentials = {
  status: () => api.get<AiCredentialsStatus>(AI_CREDENTIALS_PATH),
  save: (api_key: string, codigo?: string) => api.post<AiCredentialsStatus>(AI_CREDENTIALS_PATH, { api_key, ...(codigo ? { codigo } : {}) }),
  /** Con código de confirmación cuando el programa lo pide (428). */
  remove: (codigo?: string) => api.delete<AiCredentialsStatus | undefined>(AI_CREDENTIALS_PATH, codigo ? { codigo } : undefined),
};

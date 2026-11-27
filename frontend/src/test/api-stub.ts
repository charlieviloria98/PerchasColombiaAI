import { vi } from 'vitest';
import { resetCsrfForTests } from '../api/client';
import { jsonResponse } from './utils';

export interface Call {
  method: string;
  path: string;
  body: unknown;
}

type Handler = Response | ((call: Call) => Response);

/**
 * Simula el backend. Las claves son "METODO /ruta" (sin la cadena de consulta; si no hay
 * coincidencia exacta se prueba con la consulta). Lo que no esté definido responde 404 con
 * el cuerpo de error del programa. /api/csrf siempre responde.
 */
export function stubApi(routes: Record<string, Handler>) {
  resetCsrfForTests();
  const calls: Call[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string, init?: RequestInit) => {
      const url = String(input);
      const path = url.split('?')[0] as string;
      const method = (init?.method ?? 'GET').toUpperCase();
      const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined;
      if (path === '/api/csrf') return Promise.resolve(jsonResponse({ csrf_token: 't', header: 'X-CSRF-Token' }));
      const call: Call = { method, path: url, body };
      calls.push(call);
      const h = routes[`${method} ${url}`] ?? routes[`${method} ${path}`];
      if (!h) return Promise.resolve(jsonResponse({ error: { code: 'no_encontrado', message: 'No existe.' } }, 404));
      return Promise.resolve(typeof h === 'function' ? h(call) : h.clone());
    }),
  );
  return calls;
}

export const ok = (body: unknown, status = 200): Response => jsonResponse(body, status);
export const fail = (status: number, code: string, message: string): Response => jsonResponse({ error: { code, message } }, status);

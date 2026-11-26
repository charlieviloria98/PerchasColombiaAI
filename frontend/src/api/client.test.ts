import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, api, isUnauthorized, resetCsrfForTests, userMessage } from './client';
import { jsonResponse } from '../test/utils';

const fetchMock = vi.fn();

beforeEach(() => {
  resetCsrfForTests();
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('client.ts', () => {
  it('GET usa credentials same-origin y no pide CSRF', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ modo_real: false }));
    const data = await api.get<{ modo_real: boolean }>('/api/settings');
    expect(data.modo_real).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/settings');
    expect(init.credentials).toBe('same-origin');
    expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBeUndefined();
  });

  it('POST obtiene el token de /api/csrf y lo envía en X-CSRF-Token con JSON', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ csrf_token: 'tok-123', header: 'X-CSRF-Token' }))
      .mockResolvedValueOnce(jsonResponse({ ok: true }));
    await api.post('/api/automation/pause', { motivo: 'prueba' });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/csrf');
    const [, init] = fetchMock.mock.calls[1] as [string, RequestInit];
    const headers = init.headers as Record<string, string>;
    expect(init.method).toBe('POST');
    expect(init.credentials).toBe('same-origin');
    expect(headers['X-CSRF-Token']).toBe('tok-123');
    expect(headers['Content-Type']).toBe('application/json');
    expect(init.body).toBe(JSON.stringify({ motivo: 'prueba' }));
  });

  it('reutiliza el token CSRF en las siguientes mutaciones', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ csrf_token: 'abc' }))
      .mockResolvedValue(jsonResponse({ ok: true }));
    await api.put('/api/schedule', { manana: '08:00' });
    await api.patch('/api/x', {});
    await api.delete('/api/y');
    const csrfCalls = fetchMock.mock.calls.filter((c) => c[0] === '/api/csrf');
    expect(csrfCalls).toHaveLength(1);
    const del = fetchMock.mock.calls[3] as [string, RequestInit];
    expect((del[1].headers as Record<string, string>)['X-CSRF-Token']).toBe('abc');
  });

  it('un 401 marca la sesión como no autorizada y lanza error', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ error: { code: 'x', message: 'y' } }, 401));
    await expect(api.get('/api/settings')).rejects.toMatchObject({ status: 401 });
    expect(isUnauthorized()).toBe(true);
  });

  it('convierte {"error":{code,message}} en ApiError con el mensaje en español', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ error: { code: 'presupuesto_agotado', message: 'Llegó al presupuesto de esta semana.' } }, 409),
    );
    const err = await api.get('/api/x').catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('presupuesto_agotado');
    expect(userMessage(err)).toBe('Llegó al presupuesto de esta semana.');
  });

  it('usa un mensaje en español cuando el error no tiene el formato esperado', async () => {
    fetchMock.mockResolvedValueOnce(new Response('<html>boom</html>', { status: 500 }));
    const err = await api.get('/api/x').catch((e: unknown) => e);
    expect(userMessage(err)).toMatch(/Sus datos están a salvo/);
  });

  it('un fallo de red produce el aviso de "programa apagado"', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    const err = await api.get('/api/x').catch((e: unknown) => e);
    expect((err as ApiError).code).toBe('sin_conexion');
    expect(userMessage(err)).toMatch(/ventana negra/);
  });

  it('un 403 de CSRF renueva el token y reintenta una vez', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ csrf_token: 'viejo' }))
      .mockResolvedValueOnce(jsonResponse({ error: { code: 'csrf_invalido', message: 'Token vencido.' } }, 403))
      .mockResolvedValueOnce(jsonResponse({ csrf_token: 'nuevo' }))
      .mockResolvedValueOnce(jsonResponse({ ok: true }));
    await expect(api.post('/api/z', {})).resolves.toEqual({ ok: true });
    const last = fetchMock.mock.calls[3] as [string, RequestInit];
    expect((last[1].headers as Record<string, string>)['X-CSRF-Token']).toBe('nuevo');
  });

  it('rechaza rutas absolutas (solo misma origen)', async () => {
    await expect(api.get('https://example.com/x')).rejects.toThrow();
    await expect(api.get('//example.com/x')).rejects.toThrow();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

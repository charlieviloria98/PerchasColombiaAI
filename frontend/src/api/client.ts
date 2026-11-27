/**
 * Cliente HTTP del panel.
 *
 * - Misma origen, cookie de sesión (`credentials: 'same-origin'`).
 * - Token CSRF: se obtiene de GET /api/csrf y se envía en `X-CSRF-Token` en
 *   POST/PUT/PATCH/DELETE junto con `Content-Type: application/json`.
 * - 401: se marca la sesión como no autorizada y la interfaz muestra la
 *   pantalla "Abra el panel desde el acceso directo Perchas Colombia AI".
 * - Errores `{"error":{"code","message"}}` se convierten en `ApiError` con
 *   mensaje en español listo para mostrar al usuario.
 *
 * Nunca se guardan tokens en localStorage: el CSRF vive solo en memoria.
 */

export interface ApiErrorBody {
  error: { code: string; message: string };
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

export class UnauthorizedError extends ApiError {
  constructor(message = UNAUTHORIZED_MESSAGE) {
    super(401, 'no_autorizado', message);
    this.name = 'UnauthorizedError';
  }
}

export const UNAUTHORIZED_MESSAGE = 'Abra el panel desde el acceso directo Perchas Colombia AI.';
export const NETWORK_MESSAGE =
  'No puedo hablar con el programa de Perchas en este computador. Revise que esté encendido (ventana negra abierta).';

const FALLBACK_MESSAGES: Record<number, string> = {
  400: 'La solicitud no es válida. Revise los datos e intente de nuevo.',
  403: 'El programa rechazó esta acción por seguridad. Recargue la página e intente de nuevo.',
  404: 'Esta sección todavía no está disponible en el programa.',
  409: 'Esta acción choca con el estado actual. Actualice la pantalla e intente de nuevo.',
  422: 'Hay datos que no se pudieron validar. Revise el formulario.',
  429: 'Hay demasiadas solicitudes seguidas. Espere un momento e intente de nuevo.',
  500: 'No pudimos cargar esta pantalla. Sus datos están a salvo. Intente de nuevo en un momento.',
  502: 'El programa no respondió bien. Sus datos están a salvo. Intente de nuevo en un momento.',
  503: 'El programa está ocupado. Intente de nuevo en un momento.',
};

/* ---------- Estado de sesión (401) ---------- */

type Listener = () => void;
let unauthorized = false;
const listeners = new Set<Listener>();

export function isUnauthorized(): boolean {
  return unauthorized;
}
export function subscribeAuth(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
export function markUnauthorized(value = true): void {
  if (unauthorized === value) return;
  unauthorized = value;
  listeners.forEach((l) => l());
}

/* ---------- CSRF ---------- */

interface CsrfResponse {
  csrf_token: string;
  header?: string;
}

let csrfToken: string | null = null;
let csrfHeader = 'X-CSRF-Token';
let csrfInFlight: Promise<void> | null = null;

export function resetCsrfForTests(): void {
  csrfToken = null;
  csrfHeader = 'X-CSRF-Token';
  csrfInFlight = null;
  unauthorized = false;
}

async function ensureCsrf(force = false): Promise<void> {
  if (csrfToken && !force) return;
  if (!csrfInFlight) {
    csrfInFlight = (async () => {
      const data = await send<CsrfResponse>('GET', '/api/csrf', undefined, false);
      if (!data || typeof data.csrf_token !== 'string' || data.csrf_token === '') {
        throw new ApiError(500, 'csrf_invalido', FALLBACK_MESSAGES[500] ?? 'Error inesperado.');
      }
      csrfToken = data.csrf_token;
      csrfHeader = data.header || 'X-CSRF-Token';
    })().finally(() => {
      csrfInFlight = null;
    });
  }
  await csrfInFlight;
}

/* ---------- Solicitud ---------- */

const MUTATING = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

export type QueryValue = string | number | boolean | null | undefined;

export function buildQuery(params?: Record<string, QueryValue>): string {
  if (!params) return '';
  const usp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue;
    usp.set(k, String(v));
  }
  const s = usp.toString();
  return s ? `?${s}` : '';
}

function isErrorBody(x: unknown): x is ApiErrorBody {
  if (typeof x !== 'object' || x === null) return false;
  const e = (x as { error?: unknown }).error;
  return (
    typeof e === 'object' &&
    e !== null &&
    typeof (e as { code?: unknown }).code === 'string' &&
    typeof (e as { message?: unknown }).message === 'string'
  );
}

async function send<T>(method: string, path: string, body: unknown, withCsrf: boolean): Promise<T> {
  if (!path.startsWith('/') || path.startsWith('//')) {
    throw new Error('Las rutas de la API deben ser relativas a la misma origen.');
  }
  const headers: Record<string, string> = { Accept: 'application/json' };
  const init: RequestInit = { method, credentials: 'same-origin', headers };
  if (MUTATING.has(method)) {
    if (typeof FormData !== 'undefined' && body instanceof FormData) {
      // Multipart: el navegador pone el Content-Type con su separador.
      init.body = body;
    } else {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body ?? {});
    }
    if (withCsrf && csrfToken) headers[csrfHeader] = csrfToken;
  }

  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError(0, 'sin_conexion', NETWORK_MESSAGE);
  }

  if (res.status === 401) {
    markUnauthorized(true);
    throw new UnauthorizedError();
  }

  let payload: unknown = undefined;
  if (res.status !== 204) {
    try {
      payload = await res.json();
    } catch {
      payload = undefined;
    }
  }

  if (!res.ok) {
    if (isErrorBody(payload)) throw new ApiError(res.status, payload.error.code, payload.error.message);
    throw new ApiError(
      res.status,
      'error_http',
      FALLBACK_MESSAGES[res.status] ?? 'Ocurrió un problema inesperado. Intente de nuevo en un momento.',
    );
  }
  return payload as T;
}

export interface RequestOptions {
  query?: Record<string, QueryValue>;
  body?: unknown;
}

export async function request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
  const upper = method.toUpperCase();
  const url = `${path}${buildQuery(opts.query)}`;
  if (!MUTATING.has(upper)) return send<T>(upper, url, undefined, false);

  await ensureCsrf();
  try {
    return await send<T>(upper, url, opts.body, true);
  } catch (err) {
    // Un 403 con token ya usado puede ser un CSRF vencido (el programa se reinició): se renueva y se reintenta una vez.
    if (err instanceof ApiError && err.status === 403 && /csrf/i.test(err.code)) {
      await ensureCsrf(true);
      return send<T>(upper, url, opts.body, true);
    }
    throw err;
  }
}

export const api = {
  get: <T>(path: string, query?: Record<string, QueryValue>) => request<T>('GET', path, { query }),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, { body }),
  /** POST multipart (archivos). Se pasa un FormData. */
  upload: <T>(path: string, form: FormData) => request<T>('POST', path, { body: form }),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, { body }),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, { body }),
  delete: <T>(path: string, body?: unknown) => request<T>('DELETE', path, { body }),
};

/** Texto en español para mostrar a la persona usuaria a partir de cualquier error. */
export function userMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return 'Ocurrió un problema inesperado. Intente de nuevo en un momento.';
}

/** `true` cuando el programa aún no implementa ese servicio (404). */
export function isNotConnected(err: unknown): boolean {
  return err instanceof ApiError && err.status === 404;
}

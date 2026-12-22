import fs from 'node:fs';
import path from 'node:path';
import { test as base, expect } from '@playwright/test';
import type { Page } from '@playwright/test';
import { ARCHIVO_SESION, RESULTADOS, leerEstado } from './estado';

export { expect };

export const TAMANOS = [
  { nombre: '360x740', width: 360, height: 740 },
  { nombre: '768x1024', width: 768, height: 1024 },
  { nombre: '1440x900', width: 1440, height: 900 },
] as const;

/** Las 20 pantallas del panel (rutas de App.tsx) con un nombre de archivo estable. */
export const PANTALLAS = [
  { id: 'dashboard', ruta: '/' },
  { id: 'por-aprobar', ruta: '/aprobaciones' },
  { id: 'calendario', ruta: '/calendario' },
  { id: 'publicar', ruta: '/publicar' },
  { id: 'historial', ruta: '/historial' },
  { id: 'drive', ruta: '/drive' },
  { id: 'campanas', ruta: '/campanas' },
  { id: 'prioridades', ruta: '/prioridades' },
  { id: 'competidores', ruta: '/competidores' },
  { id: 'analitica', ruta: '/analitica' },
  { id: 'estadisticas', ruta: '/estadisticas' },
  { id: 'errores', ruta: '/errores' },
  { id: 'conexiones', ruta: '/conexiones' },
  { id: 'redes', ruta: '/redes' },
  { id: 'horarios', ruta: '/horarios' },
  { id: 'control', ruta: '/control' },
  { id: 'notificaciones', ruta: '/notificaciones' },
  { id: 'respaldos', ruta: '/respaldos' },
  { id: 'configuracion', ruta: '/configuracion' },
  { id: 'presupuesto', ruta: '/configuracion/presupuesto' },
  { id: 'privacidad', ruta: '/privacidad' },
  { id: 'negocios', ruta: '/admin' },
] as const;

export interface Observador {
  errores: string[];
  fallidas: string[];
}

/** Registra errores de consola, excepciones de la página y peticiones fallidas o con HTTP >= 400. */
// Respuestas ESPERADAS con Google desconectado (sin red externa): el explorador de Drive y las miniaturas reciben 409.
const ESPERADAS = [
  /^GET \/api\/drive\/(folders|files\/[^/]+\/thumbnail) -> HTTP 409$/,
  /status of 409.*\/api\/drive\/(folders|files\/[^/]+\/thumbnail)/,
];

export function observar(page: Page): Observador {
  const obs: Observador = { errores: [], fallidas: [] };
  page.on('console', (m) => {
    if (m.type() === 'error') {
      const t = `${m.text()} (${m.location().url})`;
      if (!ESPERADAS.some((e) => e.test(t))) obs.errores.push(t);
    }
  });
  page.on('pageerror', (e) => obs.errores.push(`excepcion: ${e.message}`));
  page.on('requestfailed', (r) => obs.fallidas.push(`${r.method()} ${r.url()} -> ${r.failure()?.errorText}`));
  page.on('response', (r) => {
    if (r.status() >= 400) {
      const t = `${r.request().method()} ${new URL(r.url()).pathname} -> HTTP ${r.status()}`;
      if (!ESPERADAS.some((e) => e.test(t))) obs.fallidas.push(t);
    }
  });
  return obs;
}

/** Espera a que la pantalla termine de cargar (sin esqueletos ni peticiones en curso). */
export async function esperarPantalla(page: Page): Promise<void> {
  await page.locator('main h1').first().waitFor({ state: 'visible' });
  await page.waitForLoadState('networkidle');
  await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0, { timeout: 10_000 });
}

/** Guarda un hallazgo (para el informe) sin fallar la prueba. */
export function anotarHallazgo(nombre: string, datos: unknown): void {
  const dir = path.join(RESULTADOS, 'hallazgos');
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, `${nombre}.json`), JSON.stringify(datos, null, 2));
}

/** Códigos de confirmación impresos por el backend de prueba (su consola), en orden. */
export function codigosDeConsola(): { etiqueta: string; codigo: string }[] {
  const texto = fs.readFileSync(leerEstado().salida, 'utf-8');
  return [...texto.matchAll(/CODIGO DE CONFIRMACION: (\d+) === \(para ([^;]+);/g)].map((m) => ({
    codigo: m[1]!,
    etiqueta: m[2]!,
  }));
}

/** Espera un código NUEVO (posterior a ``antes``) para la acción indicada y lo devuelve. */
export async function nuevoCodigo(antes: number, etiqueta: string): Promise<string> {
  const limite = Date.now() + 15_000;
  while (Date.now() < limite) {
    const todos = codigosDeConsola();
    const nuevos = todos.slice(antes).filter((c) => c.etiqueta.includes(etiqueta));
    if (nuevos.length > 0) return nuevos[nuevos.length - 1]!.codigo;
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`El backend no imprimio un codigo para «${etiqueta}».`);
}

/** POST/PUT con CSRF desde la propia página (misma origen, como lo haría el panel). */
export async function llamarApi<T = unknown>(
  page: Page,
  metodo: 'GET' | 'POST' | 'PUT',
  ruta: string,
  cuerpo?: unknown,
): Promise<{ status: number; datos: T }> {
  return page.evaluate(
    async ({ metodo, ruta, cuerpo }) => {
      const headers: Record<string, string> = {};
      if (metodo !== 'GET') {
        const c = (await (await fetch('/api/csrf')).json()) as { csrf_token: string; header?: string };
        headers[c.header ?? 'X-CSRF-Token'] = c.csrf_token;
        headers['Content-Type'] = 'application/json';
      }
      const r = await fetch(ruta, { method: metodo, headers, body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) });
      return { status: r.status, datos: (await r.json().catch(() => null)) as never };
    },
    { metodo, ruta, cuerpo },
  );
}

const CLAVE_VIENDO_COMO = 'redxoria.viendo-como';

/**
 * Como el administrador, marca en esta pestaña que ve el panel del negocio ``id`` (lo que hace
 * «Entrar como administrador»). Sin la marca, las rutas del panel rebotan a /admin.
 */
export async function entrarComoAdministrador(page: Page, id: number): Promise<void> {
  await page.evaluate(([clave, valor]) => window.sessionStorage.setItem(clave!, valor!), [CLAVE_VIENDO_COMO, String(id)]);
}

export const test = base.extend({
  // La sesión e2e es de administrador: siembra la marca del negocio activo (Perchas, id 1) salvo
  // que ya exista, y la quita en /admin para probar esa pantalla sin ella.
  context: async ({ context }, entregar) => {
    await context.addInitScript((clave) => {
      if (window.location.pathname.startsWith('/admin')) window.sessionStorage.removeItem(clave);
      else if (window.sessionStorage.getItem(clave) === null) window.sessionStorage.setItem(clave, '1');
    }, CLAVE_VIENDO_COMO);
    await entregar(context);
  },
  // eslint-disable-next-line no-empty-pattern
  baseURL: async ({}, entregar) => {
    await entregar(`http://127.0.0.1:${leerEstado().port}`);
  },
  // eslint-disable-next-line no-empty-pattern
  storageState: async ({}, entregar) => {
    await entregar(ARCHIVO_SESION);
  },
});

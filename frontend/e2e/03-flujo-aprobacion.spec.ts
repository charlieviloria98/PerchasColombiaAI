import { anotarHallazgo, esperarPantalla, expect, llamarApi, observar, test } from './fixtures';
import type { Page } from '@playwright/test';

/**
 * Prueba 4: flujo crítico en SIMULADOR.
 * Publicación manual (por el formulario del panel y por el mismo endpoint) -> "Por aprobar" con
 * contador -> editar con teléfono no autorizado (error legible) -> texto válido -> aprobar ->
 * programada y simulada en Historial y Calendario; otra se rechaza y se comprueba su estado.
 */
test.describe.configure({ mode: 'serial' });

const TEXTO_A = 'Bordados personalizados con acabados cuidados para tu marca o tu equipo de trabajo.';
const TEXTO_B = 'Gorras bordadas a la medida con hilos resistentes para tu negocio y tu equipo.';

/** Fecha local de Bogotá (UTC-5) dentro de ``dias`` días, 10:00, formato datetime-local. */
function fechaFutura(dias: number): string {
  const d = new Date(Date.now() - 5 * 3600_000 + dias * 86_400_000);
  return `${d.toISOString().slice(0, 10)}T10:00`;
}

async function contador(page: Page): Promise<number> {
  const etiqueta = (await page.getByTestId('header-pending').getAttribute('aria-label')) ?? '';
  return Number(etiqueta.match(/Por aprobar: (\d+)/)?.[1] ?? 0);
}

test('crear publicaciones manuales y verlas en Por aprobar con contador', async ({ page }) => {
  const obs = observar(page);
  await page.goto('/publicar');
  await esperarPantalla(page);
  expect(await contador(page)).toBe(0);

  // A) Por el formulario del panel.
  await page.getByLabel('Archivo de Drive').selectOption({ index: 1 });
  await page.getByLabel('Texto de la publicación').fill(TEXTO_A);
  await page.getByRole('checkbox', { name: 'Facebook' }).check();
  await page.getByLabel('Fecha y hora (hora de Bogotá)').fill(fechaFutura(2));
  await page.getByRole('button', { name: 'Programar publicación' }).click();
  await expect(page.getByText('La publicación quedó programada.')).toBeVisible();

  // B) Por el mismo endpoint que usa el panel (otro día: el límite diario es por día local).
  const r = await llamarApi(page, 'POST', '/api/posts/manual', {
    drive_file_id: 'e2e-img-2',
    texto: TEXTO_B,
    redes: ['facebook'],
    programada_para: `${fechaFutura(3)}:00-05:00`,
  });
  expect(r.status, JSON.stringify(r.datos)).toBe(201);
  expect(JSON.stringify(r.datos)).toContain('"simulado":true');

  await page.goto('/aprobaciones');
  await esperarPantalla(page);
  await expect(page.getByText('Hay 2 publicaciones esperando su aprobación.')).toBeVisible();
  expect(await contador(page)).toBe(2);
  await expect(page.locator('article', { hasText: TEXTO_A })).toHaveCount(1);
  await expect(page.locator('article', { hasText: TEXTO_B })).toHaveCount(1);
  expect.soft(obs.errores).toEqual([]);
});

test('editar con un teléfono no autorizado muestra un error legible y con texto válido se guarda', async ({ page }) => {
  await page.goto('/aprobaciones');
  await esperarPantalla(page);
  // Orden por hora: la primera tarjeta es la publicación A (el texto cambia al editar).
  const tarjeta = page.locator('article').first();
  await expect(tarjeta).toContainText(TEXTO_A);
  await tarjeta.getByRole('button', { name: 'Editar texto' }).click();
  const area = tarjeta.getByLabel(/Texto para/);
  await area.fill('Escríbenos al 3001234567 y pide tu bordado personalizado hoy mismo.');
  await tarjeta.getByRole('button', { name: 'Guardar texto' }).click();
  const error = tarjeta.getByText(/no pasó la revisión/i);
  await expect(error).toBeVisible();
  const mensaje = (await error.textContent()) ?? '';
  expect(mensaje.length, 'el mensaje de error debe explicar el problema').toBeGreaterThan(15);
  expect(mensaje, 'no debe mostrar detalles técnicos').not.toMatch(/traceback|undefined|\[object|HTTP \d{3}|validation/i);
  anotarHallazgo('mensaje-telefono-invalido', { mensaje });
  await expect(area).toHaveAttribute('aria-invalid', 'true');
  expect(mensaje).toMatch(/tel[eé]fono/i);

  await area.fill('Bordados con acabados cuidados y colores firmes para tu equipo de trabajo.');
  await tarjeta.getByRole('button', { name: 'Guardar texto' }).click();
  await expect(tarjeta.getByText('Bordados con acabados cuidados y colores firmes para tu equipo de trabajo.')).toBeVisible();
});

test('aprobar deja la publicación programada y simulada en Historial y Calendario', async ({ page }) => {
  await page.goto('/aprobaciones');
  await esperarPantalla(page);
  const tarjeta = page.locator('article', { hasText: 'colores firmes' });
  await tarjeta.getByRole('button', { name: /^Aprobar$/ }).click();
  await expect(page.locator('article', { hasText: 'colores firmes' })).toHaveCount(0);
  await expect.poll(() => contador(page)).toBe(1);

  await page.goto('/historial');
  await esperarPantalla(page);
  const fila = page.getByRole('row').filter({ hasText: 'Bordados personalizados' });
  await expect(fila).toContainText(/Programado/i);
  await expect(fila).toContainText('SIMULADOR');

  await page.goto('/calendario');
  await esperarPantalla(page);
  const r = await llamarApi<{ items?: unknown[] }>(page, 'GET', '/api/posts?page_size=50');
  expect(JSON.stringify(r.datos)).toContain('programado');
  await expect(page.getByTestId('simulator-ribbon')).toBeVisible();
});

test('rechazar una publicación la saca de Por aprobar y queda cancelada/rechazada', async ({ page }) => {
  await page.goto('/aprobaciones');
  await esperarPantalla(page);
  const tarjeta = page.locator('article').first(); // solo queda B
  await expect(tarjeta).toContainText(TEXTO_B);
  await tarjeta.getByRole('button', { name: /^Rechazar$/ }).click();
  const dialogo = page.getByRole('alertdialog').or(page.getByRole('dialog')).first();
  await dialogo.getByLabel('Motivo (opcional)').fill('No es la foto que quiero');
  await dialogo.getByRole('button', { name: 'Rechazar' }).click();
  await expect(page.locator('article', { hasText: TEXTO_B })).toHaveCount(0);
  await expect.poll(() => contador(page)).toBe(0);

  const r = await llamarApi<{ items: { estado: string; texto?: string }[] }>(page, 'GET', '/api/posts?page_size=50');
  const estados = (r.datos.items ?? []).map((p) => p.estado);
  anotarHallazgo('estados-tras-aprobar-y-rechazar', estados);
  expect(estados).toContain('programado');
  expect(estados.some((e) => e !== 'programado' && e !== 'pendiente_aprobacion'), `estado de la rechazada: ${estados}`).toBe(true);
  await page.goto('/historial');
  await esperarPantalla(page);
  await expect(page.getByRole('row').filter({ hasText: 'Gorras bordadas' })).toContainText(/Rechazad|Cancelad/i);
});

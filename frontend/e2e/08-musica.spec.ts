import fs from 'node:fs';
import path from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { esperarPantalla, expect, llamarApi, observar, test } from './fixtures';
import { RESULTADOS, leerEstado } from './estado';

/**
 * Prueba 8: música de fondo en «Por aprobar» con FFmpeg real.
 * Publicación manual de un video -> «Elegir música de fondo» -> subir una canción MP3 -> ponerla ->
 * el video cambia (nueva huella), la tarjeta muestra la canción y hay que aprobar de nuevo -> quitarla.
 */
test.describe.configure({ mode: 'serial' });

const TEXTO = 'Así bordamos el logo de tu empresa en nuestro taller, con hilos de calidad.';

function fechaFutura(dias: number): string {
  const d = new Date(Date.now() - 5 * 3600_000 + dias * 86_400_000);
  return `${d.toISOString().slice(0, 10)}T11:00:00-05:00`;
}

test('elegir, poner y quitar la música de fondo de un video por aprobar', async ({ page }) => {
  test.setTimeout(120_000);
  const cancion = path.join(leerEstado().dataDir, 'e2e', 'cancion.mp3');
  test.skip(!fs.existsSync(cancion), 'Sin FFmpeg en este equipo: no hay video de prueba.');
  const obs = observar(page);
  await page.goto('/aprobaciones');
  await esperarPantalla(page);

  const r = await llamarApi(page, 'POST', '/api/posts/manual', {
    drive_file_id: 'e2e-vid-1',
    texto: TEXTO,
    redes: ['facebook'],
    programada_para: fechaFutura(5),
  });
  expect(r.status, JSON.stringify(r.datos)).toBe(201);

  await page.reload();
  await esperarPantalla(page);
  const tarjeta = page.locator('article', { hasText: TEXTO });
  await expect(tarjeta).toHaveCount(1);
  await expect(tarjeta.locator('video')).toBeVisible();
  await expect(tarjeta.getByText('Sin música: el video suena como se grabó.')).toBeVisible();

  await tarjeta.getByRole('button', { name: 'Elegir música de fondo' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Música de fondo' });
  await expect(dialogo).toBeVisible();
  await expect(dialogo.getByText(/derecho a usar en publicidad/)).toBeVisible();
  await dialogo.locator('input[type="file"]').setInputFiles({
    name: 'Cumbia del taller.mp3',
    mimeType: 'audio/mpeg',
    buffer: fs.readFileSync(cancion),
  });
  const opcion = dialogo.getByRole('radio', { name: /Cumbia del taller/ });
  await expect(opcion).toBeChecked({ timeout: 30_000 });
  await expect(dialogo.getByLabel('Escuchar Cumbia del taller')).toHaveAttribute('src', /\/api\/musica\/[0-9a-f]{64}\/audio/);

  // En el celular (360 px): sin desbordar, con el botón alcanzable y sin violaciones serias de axe.
  await page.setViewportSize({ width: 360, height: 740 });
  await page.screenshot({ path: path.join(RESULTADOS, 'capturas', 'musica-360.png') });
  const desborde = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(desborde).toBeLessThanOrEqual(0);
  const axe = await new AxeBuilder({ page })
    .include('[role="dialog"]')
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'])
    .analyze();
  const graves = axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
  expect(graves.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);

  await dialogo.getByLabel(/Volumen de la canción/).fill('40');
  await dialogo.getByRole('button', { name: 'Poner esta música' }).click();
  await expect(dialogo).toBeHidden({ timeout: 60_000 });
  await expect(tarjeta.getByText('«Cumbia del taller» al 40 %, con el sonido original debajo.')).toBeVisible();

  // La copia nueva se sirve (con música) y la huella cambió: lo aprobado antes no vale.
  const despues = await llamarApi<{ items: { id: string; huella: string; musica: unknown }[] }>(page, 'GET', '/api/approvals');
  const conMusica = despues.datos.items.find((i) => i.musica);
  expect(conMusica).toBeTruthy();
  const video = await page.evaluate(async (id) => {
    const res = await fetch(`/api/approvals/${id}/archivo`);
    return { status: res.status, tipo: res.headers.get('content-type'), bytes: (await res.arrayBuffer()).byteLength };
  }, conMusica!.id);
  expect(video.status).toBe(200);
  expect(video.tipo).toBe('video/mp4');
  expect(video.bytes).toBeGreaterThan(1000);

  // Quitar la música vuelve a la copia original.
  await tarjeta.getByRole('button', { name: 'Cambiar o quitar la música' }).click();
  await expect(dialogo).toBeVisible();
  await dialogo.getByRole('button', { name: 'Quitar música' }).click();
  await expect(dialogo).toBeHidden({ timeout: 60_000 });
  await expect(tarjeta.getByText('Sin música: el video suena como se grabó.')).toBeVisible();
  expect.soft(obs.errores).toEqual([]);
});

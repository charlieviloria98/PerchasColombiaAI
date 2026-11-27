import { esperarPantalla, expect, llamarApi, test } from './fixtures';

/** Sin red externa: Google y Composio quedan desconectados y las pantallas lo muestran con claridad. */
test('Conexiones muestra Google y Composio como no conectados (sin errores técnicos)', async ({ page }) => {
  const externas: string[] = [];
  page.on('request', (r) => {
    const u = new URL(r.url());
    if (u.hostname !== '127.0.0.1') externas.push(r.url());
  });
  await page.goto('/conexiones');
  await esperarPantalla(page);
  const cuerpo = page.locator('main');
  await expect(cuerpo).toContainText(/Google/);
  await expect(cuerpo).toContainText(/Composio/);
  await expect(cuerpo).toContainText(/no (est[aá] )?conectad|sin conectar|desconectad|sin configurar|no configurad/i);
  await expect(cuerpo).not.toContainText(/traceback|undefined|\[object Object\]|NaN/i);
  expect(externas, 'el panel no debe pedir recursos fuera de 127.0.0.1').toEqual([]);
});

test('el estado del sistema declara todos los servicios simulados y sin configurar', async ({ page }) => {
  await page.goto('/');
  await esperarPantalla(page);
  const r = await llamarApi<{ servicios: { id: string; estado: string; simulado: boolean }[] }>(page, 'GET', '/api/system/status');
  const porId = Object.fromEntries(r.datos.servicios.map((s) => [s.id, s]));
  for (const id of ['drive', 'facebook', 'instagram', 'tiktok', 'whatsapp']) {
    expect(porId[id]?.estado, id).toBe('sin_configurar');
    expect(porId[id]?.simulado, id).toBe(true);
  }
});

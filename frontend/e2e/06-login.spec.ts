import fs from 'node:fs';
import path from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { TAMANOS, expect, observar, test } from './fixtures';
import { RESULTADOS } from './estado';

/**
 * Login multicliente: la pantalla /login (sin sesión) en los 3 tamaños y en tema claro y oscuro,
 * sin violaciones serias de axe ni desbordamiento; una navegación sin sesión va a /login; y
 * «Continuar con Google» sin credenciales configuradas vuelve con un aviso claro.
 */
test.use({ storageState: { cookies: [], origins: [] } });

for (const tam of TAMANOS) {
  for (const esquema of ['light', 'dark'] as const) {
    test(`login @ ${tam.nombre} (${esquema})`, async ({ page }) => {
      await page.setViewportSize({ width: tam.width, height: tam.height });
      await page.emulateMedia({ colorScheme: esquema });
      const obs = observar(page);
      await page.goto('/login');
      await expect(page.getByRole('heading', { name: 'Inicie sesión' })).toBeVisible();
      await expect(page.getByRole('link', { name: 'Continuar con Google' })).toBeVisible();
      const medidas = await page.evaluate(() => ({
        ancho: document.documentElement.scrollWidth,
        visible: window.innerWidth,
      }));
      expect(medidas.ancho).toBeLessThanOrEqual(medidas.visible);
      const axe = await new AxeBuilder({ page }).analyze();
      const graves = axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
      expect(graves.map((v) => v.id)).toEqual([]);
      expect(obs.errores).toEqual([]);
      expect(obs.fallidas).toEqual([]);
      const dir = path.join(RESULTADOS, 'capturas', 'login');
      fs.mkdirSync(dir, { recursive: true });
      await page.screenshot({ path: path.join(dir, `login-${tam.nombre}-${esquema}.png`), fullPage: true });
    });
  }
}

test('sin sesión, el panel lleva a /login', async ({ page }) => {
  await page.goto('/aprobaciones');
  await expect(page).toHaveURL(/\/login$/);
});

test('sin credenciales de Google avisa en la misma pantalla', async ({ page }) => {
  await page.goto('/login');
  await page.getByRole('link', { name: 'Continuar con Google' }).click();
  await expect(page).toHaveURL(/\/login\?error=no_configurado$/);
  await expect(page.getByRole('alert')).toContainText('todavía no está configurado');
});

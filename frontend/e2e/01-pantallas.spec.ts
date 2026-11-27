import fs from 'node:fs';
import path from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { PANTALLAS, TAMANOS, esperarPantalla, expect, observar, test } from './fixtures';
import { RESULTADOS } from './estado';

/**
 * Pruebas 1, 2 y 6: cada pantalla en cada tamaño carga sin errores de consola ni peticiones
 * fallidas, sin desbordamiento horizontal, con la cinta SIMULADOR amarilla, y sin violaciones
 * serias/críticas de axe-core (las demás se guardan en el informe).
 */
for (const tam of TAMANOS) {
  test.describe(`pantallas ${tam.nombre}`, () => {
    test.use({ viewport: { width: tam.width, height: tam.height } });

    for (const pantalla of PANTALLAS) {
      test(`${pantalla.id} (${pantalla.ruta}) @ ${tam.nombre}`, async ({ page }) => {
        const obs = observar(page);
        await page.goto(pantalla.ruta);
        await esperarPantalla(page);

        // Sin desbordamiento horizontal de la página.
        const medidas = await page.evaluate(() => ({
          ancho: document.documentElement.scrollWidth,
          visible: window.innerWidth,
        }));
        expect.soft(medidas.ancho, `desbordamiento horizontal (${medidas.ancho} > ${medidas.visible})`).toBeLessThanOrEqual(
          medidas.visible,
        );

        // Cinta SIMULADOR visible y amarilla.
        const cinta = page.getByTestId('simulator-ribbon');
        await expect.soft(cinta).toBeVisible();
        const [r, g, b] = await cinta.evaluate((el) => {
          const m = getComputedStyle(el).backgroundColor.match(/[\d.]+/g) ?? [];
          return m.slice(0, 3).map(Number);
        });
        expect.soft(r! >= 200 && g! >= 150 && b! <= 150, `la cinta no es amarilla: rgb(${r},${g},${b})`).toBe(true);
        await expect.soft(cinta).toContainText('SIMULADOR');

        // Navegación usable: en pantallas < 1024 px hay botón de menú de tamaño táctil; si no, menú lateral.
        if (tam.width < 1024) {
          const menu = page.getByRole('button', { name: /menú/i }).first();
          await expect.soft(menu).toBeVisible();
          const caja = await menu.boundingBox();
          expect.soft(Math.min(caja?.width ?? 0, caja?.height ?? 0), 'objetivo táctil del menú < 40 px').toBeGreaterThanOrEqual(40);
        } else {
          await expect.soft(page.getByRole('navigation', { name: 'Principal' })).toBeVisible();
        }

        await page.screenshot({ path: path.join(RESULTADOS, 'capturas', `${pantalla.id}-${tam.nombre}.png`), fullPage: true });

        // axe-core (WCAG 2.0/2.1/2.2 A y AA + buenas prácticas).
        const axe = await new AxeBuilder({ page })
          .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'])
          .analyze();
        const resumen = axe.violations.map((v) => ({
          id: v.id,
          impacto: v.impact,
          ayuda: v.help,
          nodos: v.nodes.length,
          ejemplo: v.nodes[0]?.target.join(' '),
        }));
        fs.writeFileSync(
          path.join(RESULTADOS, 'axe', `${pantalla.id}-${tam.nombre}.json`),
          JSON.stringify({ pantalla: pantalla.id, tamano: tam.nombre, violaciones: resumen }, null, 2),
        );
        const graves = resumen.filter((v) => v.impacto === 'serious' || v.impacto === 'critical');
        expect.soft(graves, `axe serias/críticas: ${JSON.stringify(graves)}`).toEqual([]);

        expect.soft(obs.errores, 'errores de consola').toEqual([]);
        expect.soft(obs.fallidas, 'peticiones fallidas').toEqual([]);
      });
    }
  });
}

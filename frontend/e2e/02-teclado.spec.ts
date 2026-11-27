import { esperarPantalla, expect, test } from './fixtures';
import type { Page } from '@playwright/test';

/** Prueba 3: teclado. Tab con foco visible, diálogos que atrapan el foco y cierran con Escape. */

interface Foco {
  descripcion: string;
  visible: boolean;
  indicador: boolean;
}

async function focoActual(page: Page): Promise<Foco> {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return { descripcion: 'body', visible: false, indicador: false };
    const cs = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    const outline = cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0;
    const sombra = cs.boxShadow !== 'none' && cs.boxShadow !== '';
    const borde = parseFloat(cs.borderWidth) >= 2;
    return {
      descripcion: `${el.tagName.toLowerCase()}${el.id ? '#' + el.id : ''} «${(el.getAttribute('aria-label') ?? el.textContent ?? '').trim().slice(0, 40)}»`,
      visible: rect.width > 0 && rect.height > 0,
      indicador: outline || sombra || borde,
    };
  });
}

test.describe('teclado', () => {
  for (const ruta of ['/', '/aprobaciones', '/publicar', '/configuracion/presupuesto']) {
    test(`Tab recorre ${ruta} con foco visible`, async ({ page }) => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto(ruta);
      await esperarPantalla(page);
      await page.keyboard.press('Tab');
      expect(await focoActual(page), 'el primer Tab debe llegar a «Saltar al contenido»').toMatchObject({
        descripcion: expect.stringContaining('Saltar al contenido'),
      });
      const sinIndicador: string[] = [];
      const vistos = new Set<string>();
      for (let i = 0; i < 60; i++) {
        const f = await focoActual(page);
        vistos.add(f.descripcion);
        if (f.descripcion === 'body') break;
        if (!f.visible || !f.indicador) sinIndicador.push(f.descripcion);
        await page.keyboard.press('Tab');
      }
      expect(vistos.size, 'Tab debe recorrer varios elementos distintos').toBeGreaterThan(10);
      expect(sinIndicador, 'elementos enfocados sin indicador de foco visible').toEqual([]);
    });
  }

  test('el menú móvil atrapa el foco y se cierra con Escape', async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    await page.goto('/');
    await esperarPantalla(page);
    const abrir = page.getByRole('button', { name: /abrir menú|menú/i }).first();
    await abrir.focus();
    await page.keyboard.press('Enter');
    const cajon = page.getByRole('dialog', { name: 'Menú de navegación' });
    await expect(cajon).toBeVisible();
    for (let i = 0; i < 30; i++) {
      await page.keyboard.press('Tab');
      expect(await cajon.evaluate((d) => d.contains(document.activeElement)), `Tab ${i + 1} salió del menú`).toBe(true);
    }
    await page.keyboard.press('Shift+Tab');
    expect(await cajon.evaluate((d) => d.contains(document.activeElement))).toBe(true);
    await page.keyboard.press('Escape');
    await expect(cajon).toHaveCount(0);
  });

  test('el diálogo de código atrapa el foco, y Escape lo cierra devolviendo el foco', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/horarios');
    await esperarPantalla(page);
    const manana = page.getByLabel('Franja de la mañana');
    const original = await manana.inputValue();
    await manana.fill(original === '06:00' ? '06:30' : '06:00');
    const guardar = page.getByRole('button', { name: 'Guardar cambios' });
    await guardar.click();
    const dialogo = page.getByRole('alertdialog');
    await expect(dialogo).toBeVisible();
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press('Tab');
      expect(await dialogo.evaluate((d) => d.contains(document.activeElement)), `Tab ${i + 1} salió del diálogo`).toBe(true);
    }
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Shift+Tab');
      expect(await dialogo.evaluate((d) => d.contains(document.activeElement)), `Shift+Tab ${i + 1} salió del diálogo`).toBe(true);
    }
    await page.keyboard.press('Escape');
    await expect(dialogo).toHaveCount(0);
    // Nada se guardó: el valor sigue marcado como "sin guardar" y el servidor conserva el original.
    await expect(page.getByText('Cambios sin guardar')).toBeVisible();
    // El foco vuelve a un elemento de la página (no se pierde en <body>).
    const foco = await focoActual(page);
    expect.soft(foco.descripcion, 'tras cerrar con Escape el foco se perdió en <body>').not.toBe('body');
  });

  test('el diálogo de pausa (confirmación simple) se cierra con Escape', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/control');
    await esperarPantalla(page);
    await page.getByRole('button', { name: 'Pausar todo' }).first().click();
    const dialogo = page.getByRole('alertdialog').or(page.getByRole('dialog')).first();
    await expect(dialogo).toBeVisible();
    for (let i = 0; i < 8; i++) {
      await page.keyboard.press('Tab');
      expect(await dialogo.evaluate((d) => d.contains(document.activeElement))).toBe(true);
    }
    await page.keyboard.press('Escape');
    await expect(dialogo).toHaveCount(0);
  });
});

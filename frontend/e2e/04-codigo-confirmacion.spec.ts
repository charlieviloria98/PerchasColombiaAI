import { esperarPantalla, codigosDeConsola, expect, nuevoCodigo, test } from './fixtures';

/**
 * Prueba 5: acciones críticas (HTTP 428). El código se lee de la consola del backend de prueba
 * (su salida estándar), nunca de la página.
 */
test.describe.configure({ mode: 'serial' });

test('cambiar horarios: código erróneo muestra error; con el correcto se aplica', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/horarios');
  await esperarPantalla(page);
  await page.getByLabel('Franja de la mañana').fill('07:15');
  await page.getByRole('button', { name: 'Guardar cambios' }).click();

  const dialogo = page.getByRole('alertdialog');
  await expect(dialogo).toBeVisible();
  const antes = codigosDeConsola().length;
  await dialogo.getByRole('button', { name: 'Pedir código' }).click();
  const bueno = await nuevoCodigo(antes, 'cambiar los horarios');
  expect(bueno).toMatch(/^\d{4,8}$/);

  // Código erróneo.
  const malo = bueno === '000000' ? '111111' : '000000';
  await dialogo.getByLabel('Código de confirmación').fill(malo.slice(0, bueno.length));
  await dialogo.getByRole('button', { name: 'Guardar horarios' }).click();
  await expect(dialogo.getByRole('alert')).toContainText(/código no es correcto/i);
  await expect(dialogo).toBeVisible();

  // Código correcto: puede haberse invalidado con el intento; se pide otro si hace falta.
  await page.waitForTimeout(5500); // enfriamiento de 5 s entre códigos de la misma acción
  const n = codigosDeConsola().length;
  await dialogo.getByRole('button', { name: 'Pedir otro código' }).click();
  const nuevo = await nuevoCodigo(n, 'cambiar los horarios');
  await dialogo.getByLabel('Código de confirmación').fill(nuevo);
  await dialogo.getByRole('button', { name: 'Guardar horarios' }).click();
  await expect(page.getByText('Los horarios quedaron guardados.')).toBeVisible();
  await expect(dialogo).toHaveCount(0);

  await page.reload();
  await esperarPantalla(page);
  await expect(page.getByLabel('Franja de la mañana')).toHaveValue('07:15');
});

test('reanudar la automatización pide código (428) y con el correcto queda activa', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/control');
  await esperarPantalla(page);
  await page.getByRole('button', { name: 'Pausar todo' }).first().click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Pausar todo' }).click();
  await expect(page.getByText('Automatización en pausa').first()).toBeVisible();

  await page.getByRole('button', { name: 'Reanudar' }).first().click();
  // 1.er paso: confirmación simple; 2.º paso: el diálogo del código (428).
  await page.getByRole('alertdialog', { name: /Reanudar la automatización/ }).getByRole('button', { name: 'Reanudar' }).click();
  const dialogo = page.getByRole('alertdialog', { name: /Confirmar/ });
  await expect(dialogo).toBeVisible();
  const antes = codigosDeConsola().length;
  await dialogo.getByRole('button', { name: 'Pedir código' }).click();
  const codigo = await nuevoCodigo(antes, 'reanudar la automatización');
  await dialogo.getByLabel('Código de confirmación').fill(codigo);
  await dialogo.getByRole('button', { name: 'Reanudar' }).click();
  await expect(page.getByText('Automatización activa').first()).toBeVisible();
  await expect(dialogo).toHaveCount(0);
});

test('el código no se muestra en la página (solo en la consola del lanzador)', async ({ page }) => {
  await page.waitForTimeout(5500); // enfriamiento de 5 s desde el último código de «cambiar horarios»
  await page.goto('/horarios');
  await esperarPantalla(page);
  await page.getByLabel('Franja de la tarde').fill('15:45');
  await page.getByRole('button', { name: 'Guardar cambios' }).click();
  const dialogo = page.getByRole('alertdialog');
  const antes = codigosDeConsola().length;
  await dialogo.getByRole('button', { name: 'Pedir código' }).click();
  const codigo = await nuevoCodigo(antes, 'cambiar los horarios');
  const texto = (await page.locator('body').innerText()) + (await page.content());
  expect(texto).not.toContain(codigo);
  await page.keyboard.press('Escape');
});

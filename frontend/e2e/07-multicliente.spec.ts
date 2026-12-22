import AxeBuilder from '@axe-core/playwright';
import { codigosDeConsola, entrarComoAdministrador, esperarPantalla, expect, llamarApi, nuevoCodigo, observar, test } from './fixtures';

/**
 * Etapa 2: un cliente nuevo tiene su propia instancia y su propia base. El administrador lo
 * crea, entra a su panel (franja «Viendo como …»), el panel carga sin errores con datos
 * vacíos y propios, y al volver a Perchas sus datos siguen ahí. Al terminar se vuelve a Perchas
 * para no afectar a las demás pruebas (comparten la sesión).
 */
test('el panel de un cliente nuevo es independiente del de Perchas', async ({ page }) => {
  const obs = observar(page);
  await page.goto('/');
  await esperarPantalla(page);

  const horariosPerchas = await llamarApi<{ ajustes?: unknown }>(page, 'GET', '/api/settings');
  expect(horariosPerchas.status).toBe(200);

  const creado = await llamarApi<{ id: number; operativo: boolean }>(page, 'POST', '/api/admin/clientes', {
    nombre: 'Tienda E2E',
  });
  expect(creado.status).toBe(201);
  expect(creado.datos.operativo).toBe(true);

  try {
    const cambio = await llamarApi(page, 'POST', '/api/auth/cliente-activo', { cliente_id: creado.datos.id });
    expect(cambio.status).toBe(200);
    await entrarComoAdministrador(page, creado.datos.id);

    // Cambia un ajuste SOLO en la tienda. El código se pide a la plataforma (uno solo para todas
    // las instancias) y lo valida la instancia de la tienda.
    const antes = codigosDeConsola().length;
    const pedido = await llamarApi(page, 'POST', '/api/confirmation/request', { accion: 'cambiar_horarios' });
    expect(pedido.status).toBeLessThan(300);
    const codigo = await nuevoCodigo(antes, 'cambiar los horarios');
    const put = await llamarApi(page, 'PUT', '/api/settings/horarios', {
      valor: { horas: ['07:30'], zona_horaria: 'America/Bogota' },
      codigo,
    });
    expect(put.status).toBe(200);

    for (const ruta of ['/', '/aprobaciones', '/calendario', '/horarios']) {
      await page.goto(ruta);
      await esperarPantalla(page);
      await expect(page.getByText('Viendo como')).toBeVisible();
      await expect(page.getByText('Tienda E2E').first()).toBeVisible();
    }
    const axe = await new AxeBuilder({ page }).analyze();
    const graves = axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
    expect(graves.map((v) => v.id)).toEqual([]);

    const tienda = await llamarApi(page, 'GET', '/api/settings');
    expect(JSON.stringify(tienda.datos)).toContain('07:30');
  } finally {
    await llamarApi(page, 'POST', '/api/auth/cliente-activo', { cliente_id: 1 });
    await entrarComoAdministrador(page, 1);
  }

  const perchas = await llamarApi(page, 'GET', '/api/settings');
  expect(JSON.stringify(perchas.datos)).not.toContain('07:30');
  expect(obs.errores).toEqual([]);
  expect(obs.fallidas).toEqual([]);
});

/**
 * Borrar un cliente desde la pantalla Negocios (/admin): hay que suspenderlo, escribir su nombre y dar el
 * código de confirmación. Después desaparece de la lista y su panel ya no existe.
 */
test('el administrador borra un cliente suspendido con todos sus datos', async ({ page }) => {
  const obs = observar(page);
  const nombre = `Borrar E2E ${Date.now()}`;
  await page.goto('/');
  await esperarPantalla(page);
  const creado = await llamarApi<{ id: number }>(page, 'POST', '/api/admin/clientes', { nombre });
  expect(creado.status).toBe(201);
  // Entra una vez a su panel: así su instancia y su carpeta de datos existen.
  expect((await llamarApi(page, 'POST', '/api/auth/cliente-activo', { cliente_id: creado.datos.id })).status).toBe(200);
  expect((await llamarApi(page, 'GET', '/api/settings')).status).toBe(200);
  expect((await llamarApi(page, 'POST', '/api/auth/cliente-activo', { cliente_id: 1 })).status).toBe(200);

  await page.goto('/admin');
  await esperarPantalla(page);
  const tarjeta = page.locator('li', { has: page.getByRole('heading', { name: nombre }) });
  await expect(tarjeta.getByRole('button', { name: 'Borrar cliente' })).toHaveCount(0);
  await tarjeta.getByRole('button', { name: 'Suspender acceso' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Suspender' }).click();

  await tarjeta.getByRole('button', { name: 'Borrar cliente' }).click();
  const confirmar = page.getByRole('alertdialog', { name: `¿Borrar ${nombre} y todos sus datos?` });
  await expect(confirmar.getByRole('button', { name: 'Borrar para siempre' })).toBeDisabled();
  await confirmar.getByLabel(`Para continuar, escriba ${nombre}`).fill(nombre);
  await confirmar.getByRole('button', { name: 'Borrar para siempre' }).click();

  const dialogo = page.getByRole('alertdialog', { name: /Confirmar/ });
  await expect(dialogo).toBeVisible();
  const antes = codigosDeConsola().length;
  await dialogo.getByRole('button', { name: 'Pedir código' }).click();
  const codigo = await nuevoCodigo(antes, 'borrar un negocio cliente');
  await dialogo.getByLabel('Código de confirmación').fill(codigo);
  await dialogo.getByRole('button', { name: 'Borrar para siempre' }).click();

  await expect(page.getByText('Cliente borrado').first()).toBeVisible();
  await expect(page.getByRole('heading', { name: nombre })).toHaveCount(0);
  const lista = await llamarApi<{ clientes: { id: number }[] }>(page, 'GET', '/api/admin/clientes');
  expect(lista.datos.clientes.map((c) => c.id)).not.toContain(creado.datos.id);
  // El 428 que abre el diálogo del código es parte del flujo normal.
  expect(obs.errores.filter((e) => !e.includes('428'))).toEqual([]);
  expect(obs.fallidas.filter((f) => !f.includes('HTTP 428'))).toEqual([]);
});

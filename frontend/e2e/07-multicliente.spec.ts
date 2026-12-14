import AxeBuilder from '@axe-core/playwright';
import { codigosDeConsola, esperarPantalla, expect, llamarApi, nuevoCodigo, observar, test } from './fixtures';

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
  }

  const perchas = await llamarApi(page, 'GET', '/api/settings');
  expect(JSON.stringify(perchas.datos)).not.toContain('07:30');
  expect(obs.errores).toEqual([]);
  expect(obs.fallidas).toEqual([]);
});

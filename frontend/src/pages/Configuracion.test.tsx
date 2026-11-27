import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { fail, ok, stubApi } from '../test/api-stub';
import { renderWithProviders } from '../test/utils';
import Configuracion from './Configuracion';

afterEach(() => vi.unstubAllGlobals());

const view = (route: string) =>
  renderWithProviders(
    <Routes>
      <Route path="/configuracion/*" element={<Configuracion />} />
      <Route path="*" element={<p>otra pantalla</p>} />
    </Routes>,
    route,
  );

describe('Configuración: aprobación por publicación (F7-04 / P-31)', () => {
  it('desactiva con el flujo de código y una advertencia clara', async () => {
    const calls = stubApi({
      'GET /api/approvals/config': ok({ activa: true, desactivar_disponible: true }),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 300 }),
      'POST /api/approvals/desactivar': ok({ activa: false, desactivar_disponible: true }),
    });
    view('/configuracion/aprobacion');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Desactivar aprobación por publicación' }));
    const dlg = await screen.findByRole('alertdialog');
    expect(dlg).toHaveTextContent(/será responsable de todo lo que se publique/i);
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '4821');
    await user.click(within(dlg).getByRole('button', { name: 'Desactivar aprobación' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/approvals/desactivar')?.body).toEqual({ codigo: '4821' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
  });

  it('un código incorrecto (428) muestra el error en el diálogo y no lo cierra', async () => {
    stubApi({
      'GET /api/approvals/config': ok({ activa: true, desactivar_disponible: true }),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 300 }),
      'POST /api/approvals/desactivar': fail(428, 'confirmacion_requerida', 'Falta el código de confirmación o no es correcto.'),
    });
    view('/configuracion/aprobacion');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Desactivar aprobación por publicación' }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '0000');
    await user.click(within(dlg).getByRole('button', { name: 'Desactivar aprobación' }));
    expect(await within(dlg).findByRole('alert')).toHaveTextContent(/código no es correcto/i);
  });

  it('si ya está desactivada ofrece volver a activarla', async () => {
    const calls = stubApi({
      'GET /api/approvals/config': ok({ activa: false, desactivar_disponible: true }),
      'POST /api/approvals/activar': ok({ activa: true, desactivar_disponible: true }),
    });
    view('/configuracion/aprobacion');
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Volver a activar la aprobación' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/api/approvals/activar')).toBe(true));
  });
});

describe('Configuración: documento maestro', () => {
  const MASTER = {
    'GET /api/master-document': ok({ version: '3', estado: 'valido', validado_en: '2026-11-20T10:00:00-05:00', errores: null }),
    'GET /api/master-document/source': ok({ id: 'doc1', nombre: 'Documento maestro Perchas' }),
    'GET /api/master-document/changes': ok({
      pendiente: {
        version: '4',
        leida_en: '2026-11-26T09:00:00-05:00',
        modificado_por: null,
        cambios: [{ seccion: 'precios', titulo: 'Precios', antes: ['Gorra $20.000'], despues: ['Gorra $25.000'], diferencias: ['-Gorra $20.000', '+Gorra $25.000'] }],
      },
      permisos: { estado: 'ok', editores: [], publico: false, alertas: [] },
      editores_autorizados: null,
      ultimo_modificador: null,
    }),
  };

  it('muestra el diff con texto de apoyo y aprueba la versión pendiente', async () => {
    const calls = stubApi({ ...MASTER, 'POST /api/master-document/approve': ok({ version: '4', aprobada: true }) });
    view('/configuracion/documento');
    const user = userEvent.setup();
    expect(await screen.findByText('Documento maestro Perchas')).toBeInTheDocument();
    const section = await screen.findByRole('region', { name: 'Cambios en Precios' });
    expect(section).toHaveTextContent('Quitado: -Gorra $20.000');
    expect(section).toHaveTextContent('Agregado: +Gorra $25.000');
    await user.click(screen.getByRole('button', { name: 'Aprobar cambios' }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByRole('button', { name: 'Aprobar cambios' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/master-document/approve')?.body).toEqual({ version: '4' }));
  });

  it('rechaza la versión pendiente', async () => {
    const calls = stubApi({ ...MASTER, 'POST /api/master-document/reject': ok({ version: '4', aprobada: false }) });
    view('/configuracion/documento');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Rechazar cambios' }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByRole('button', { name: 'Rechazar cambios' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/master-document/reject')?.body).toEqual({ version: '4' }));
  });

  it('elige el documento navegando Drive y lo lee ahora', async () => {
    const calls = stubApi({
      ...MASTER,
      'GET /api/master-document/changes': ok({ pendiente: null, permisos: {} }),
      'GET /api/master-document/candidates?padre=root&page_size=100': ok({
        items: [{ id: 'doc-9', nombre: 'Maestro 2027', ruta: '/Maestro 2027', archivos: 0, tipo: 'documento' }],
        total: 1,
        page: 1,
        page_size: 100,
      }),
      'PUT /api/master-document/source': ok({ id: 'doc-9', nombre: 'Maestro 2027' }),
      'POST /api/master-document/sync': ok({ resultado: 'pendiente_aprobacion', version: '5', errores: [], cambios_sensibles: ['precios'] }),
    });
    view('/configuracion/documento');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Cambiar documento' }));
    await user.click(await screen.findByRole('button', { name: /Elegir este documento/ }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT' && c.path === '/api/master-document/source')?.body).toEqual({ documento: 'doc-9' }));
    await user.click(screen.getByRole('button', { name: 'Leer el documento ahora' }));
    expect(await screen.findByText(/Hay cambios sensibles/i)).toBeInTheDocument();
  });
});

describe('Configuración: presupuesto y enlaces antiguos', () => {
  it('registra un gasto y muestra lo usado', async () => {
    const calls = stubApi({
      'GET /api/settings/budget': ok({ semanal_cop: 500000, usado_cop: 125000 }),
      'POST /api/settings/budget/gasto': ok({ semanal_cop: 500000, usado_cop: 175000 }),
    });
    view('/configuracion/presupuesto');
    const user = userEvent.setup();
    expect(await screen.findByRole('progressbar', { name: 'Presupuesto usado esta semana' })).toHaveAttribute('aria-valuenow', '25');
    await user.type(screen.getByLabelText('Monto gastado'), '50000');
    await user.click(screen.getByRole('button', { name: 'Registrar gasto' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/settings/budget/gasto')?.body).toEqual({ monto_cop: 50000 }));
  });

  it('redirige las secciones que pasaron a pantalla propia', async () => {
    stubApi({});
    view('/configuracion/respaldos');
    expect(await screen.findByText('otra pantalla')).toBeInTheDocument();
  });
});

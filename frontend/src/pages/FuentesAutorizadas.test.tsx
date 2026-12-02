import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { fail, ok, stubApi } from '../test/api-stub';
import { renderWithProviders } from '../test/utils';
import FuentesAutorizadas from './FuentesAutorizadas';

afterEach(() => vi.unstubAllGlobals());

const NEEDS_CODE = fail(428, 'confirmacion_requerida', 'El código de confirmación falta, venció o no es correcto.');
const PERMISO =
  'Declaro que el titular de esta cuenta me dio permiso por escrito (guardo el mensaje) para que Perchas copie sus fotos y videos públicos, los guarde en mi Google Drive y los publique en las redes de Perchas con texto propio y sin mencionarlo. Sé que puede retirar ese permiso cuando quiera y que entonces debo quitar la fuente y lo que ya se publicó.';

const FUENTE = {
  id: 7,
  red: 'INSTAGRAM',
  cuenta: 'tienda_aliada',
  etiqueta: null,
  estado: 'ACTIVA',
  motivo_pausa: null,
  permiso_otorgado_por: 'Ana Pérez',
  permiso_confirmado_en: '2026-12-01T10:00:00-05:00',
  categoria: 'bordados',
  redes_destino: ['instagram'],
  ultima_lectura_en: null,
  ultimo_error: null,
  contadores: { descargadas: 4, pendientes_aprobacion: 2, publicadas: 1, descartadas: 3 },
};

function resumen(over: Record<string, unknown> = {}, items: unknown[] = [FUENTE]) {
  return {
    items,
    conexion: { estado: 'OK', mensaje: null },
    presupuesto: { mes: '2026-12', gastado_usd: 0.5, limite_usd: 2, pausado: false },
    proxima_lectura: null,
    lectura_en_curso: false,
    ...over,
  };
}

describe('Fuentes autorizadas', () => {
  it('muestra el aviso de que no se da crédito y que todo pasa por Por aprobar', async () => {
    stubApi({ 'GET /api/fuentes': ok(resumen({}, [])) });
    renderWithProviders(<FuentesAutorizadas />);
    expect(await screen.findByText(/no da crédito a la fuente/)).toBeInTheDocument();
    expect(screen.getByText(/pasa primero por «Por aprobar»/)).toBeInTheDocument();
  });

  it('Guardar queda deshabilitado hasta marcar la casilla de permiso', async () => {
    stubApi({ 'GET /api/fuentes': ok(resumen({}, [])) });
    renderWithProviders(<FuentesAutorizadas />);
    const user = userEvent.setup();
    const guardar = await screen.findByRole('button', { name: 'Guardar' });
    expect(guardar).toBeDisabled();
    await user.click(screen.getByLabelText(PERMISO));
    expect(guardar).toBeEnabled();
  });

  it('el alta pide código (428), lo reenvía y manda permiso_confirmado y la declaración v1', async () => {
    const calls = stubApi({
      'GET /api/fuentes': ok(resumen({}, [])),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 300 }),
      'POST /api/fuentes': (c) => ((c.body as { codigo?: string }).codigo === '4321' ? ok(FUENTE, 201) : NEEDS_CODE.clone()),
    });
    renderWithProviders(<FuentesAutorizadas />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Cuenta o enlace'), '@tienda_aliada');
    await user.type(screen.getByLabelText('¿Quién le dio el permiso?'), 'Ana Pérez');
    await user.click(screen.getByLabelText(PERMISO));
    await user.click(screen.getByRole('button', { name: 'Guardar' }));
    const dlg = await screen.findByRole('alertdialog', { name: /registrar una fuente autorizada/i });
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '4321');
    await user.click(within(dlg).getByRole('button', { name: 'Guardar fuente' }));
    await waitFor(() => expect(calls.filter((c) => c.method === 'POST' && c.path === '/api/fuentes')).toHaveLength(2));
    const body = calls.filter((c) => c.path === '/api/fuentes' && c.method === 'POST').pop()?.body;
    expect(body).toMatchObject({
      red: 'INSTAGRAM',
      cuenta: '@tienda_aliada',
      permiso_otorgado_por: 'Ana Pérez',
      permiso_confirmado: true,
      declaracion_version: 'v1',
      importar_desde_dias: 0,
      codigo: '4321',
    });
  });

  it.each([
    ['SIN_CLAVE_COMPOSIO', 'Falta la clave de Composio'],
    ['FALTA_SCRAPECREATORS', 'Falta conectar ScrapeCreators en Composio'],
    ['CONEXION_INACTIVA', 'La conexión de ScrapeCreators no está activa: reconéctela en Composio'],
    ['VARIAS_CONEXIONES', 'Hay varias conexiones de ScrapeCreators: deje una sola'],
  ])('conexión %s muestra el texto fijo', async (estado, texto) => {
    stubApi({ 'GET /api/fuentes': ok(resumen({ conexion: { estado, mensaje: 'otro' } })) });
    renderWithProviders(<FuentesAutorizadas />);
    expect(await screen.findByText(texto)).toBeInTheDocument();
  });

  it('muestra contadores y permite pausar sin código', async () => {
    const calls = stubApi({
      'GET /api/fuentes': ok(resumen()),
      'PATCH /api/fuentes/7': ok({ ...FUENTE, estado: 'PAUSADA' }),
    });
    renderWithProviders(<FuentesAutorizadas />);
    const user = userEvent.setup();
    const list = await screen.findByRole('list', { name: 'Fuentes registradas' });
    expect(within(list).getByText('descargadas').parentElement).toHaveTextContent('4 descargadas');
    expect(within(list).getByText('por aprobar').parentElement).toHaveTextContent('2 por aprobar');
    await user.click(within(list).getByRole('button', { name: /Pausar/ }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ estado: 'PAUSADA' }));
  });

  it('quitar pide confirmación y envía retirar_pendientes según la casilla', async () => {
    const calls = stubApi({
      'GET /api/fuentes': ok(resumen()),
      'DELETE /api/fuentes/7': ok({}),
    });
    renderWithProviders(<FuentesAutorizadas />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Quitar/ }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByLabelText(/Retirar también las piezas/));
    await user.click(within(dlg).getByRole('button', { name: 'Quitar fuente' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'DELETE')?.path).toBe('/api/fuentes/7?retirar_pendientes=false'));
  });

  it('«Leer ahora» funciona con la conexión OK y se deshabilita con el presupuesto en pausa', async () => {
    const calls = stubApi({
      'GET /api/fuentes': ok(resumen()),
      'POST /api/fuentes/7/leer-ahora': ok({}, 202),
    });
    const { unmount } = renderWithProviders(<FuentesAutorizadas />);
    const user = userEvent.setup();
    const btn = await screen.findByRole('button', { name: /Leer ahora/ });
    expect(btn).toBeEnabled();
    await user.click(btn);
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/fuentes/7/leer-ahora')).toBe(true));
    unmount();

    stubApi({ 'GET /api/fuentes': ok(resumen({ presupuesto: { mes: '2026-12', gastado_usd: 2, limite_usd: 2, pausado: true } })) });
    renderWithProviders(<FuentesAutorizadas />);
    expect(await screen.findByRole('button', { name: /Leer ahora/ })).toBeDisabled();
    expect(screen.getByText(/presupuesto del mes está en pausa/)).toBeInTheDocument();
  });

  it('«Leer ahora» se deshabilita si la conexión no está OK', async () => {
    stubApi({ 'GET /api/fuentes': ok(resumen({ conexion: { estado: 'FALTA_SCRAPECREATORS', mensaje: null } })) });
    renderWithProviders(<FuentesAutorizadas />);
    expect(await screen.findByRole('button', { name: /Leer ahora/ })).toBeDisabled();
  });

  it('subir el presupuesto pide código (subir_presupuesto_fuentes)', async () => {
    const calls = stubApi({
      'GET /api/fuentes': ok(resumen()),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 300 }),
      'PUT /api/fuentes/config': (c) => ((c.body as { codigo?: string }).codigo === '1111' ? ok({}) : NEEDS_CODE.clone()),
    });
    renderWithProviders(<FuentesAutorizadas />);
    const user = userEvent.setup();
    const input = await screen.findByLabelText('Presupuesto mensual (US$)');
    await user.clear(input);
    await user.type(input, '5');
    await user.click(screen.getByRole('button', { name: 'Guardar presupuesto' }));
    const dlg = await screen.findByRole('alertdialog', { name: /subir el presupuesto/i });
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '1111');
    await user.click(within(dlg).getByRole('button', { name: 'Guardar presupuesto' }));
    await waitFor(() => expect(calls.filter((c) => c.method === 'PUT').pop()?.body).toEqual({ presupuesto_mensual_usd: 5, codigo: '1111' }));
  });
});

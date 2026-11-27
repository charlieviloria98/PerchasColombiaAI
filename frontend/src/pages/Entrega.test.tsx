import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { fail, ok, stubApi } from '../test/api-stub';
import { mockViewport, renderWithProviders } from '../test/utils';
import { AppShell } from '../components/layout/AppShell';
import { AiCredentialsSection } from '../components/conexiones/AiCredentialsSection';
import { RealModeSection } from '../components/conexiones/RealModeSection';
import { EditorsCard, parseEmails } from '../components/conexiones/EditorsCard';
import { ProposalsSection } from '../components/calendario/ProposalsSection';
import Campanas from './Campanas';
import Respaldos from './Respaldos';

afterEach(() => vi.unstubAllGlobals());

const REAL = (fb: boolean) => ({
  redes: {
    facebook: fb ? { activo: true, activado_en: '2026-11-27T09:00:00-05:00' } : { activo: false },
    instagram: { activo: false },
    whatsapp: { activo: false },
    tiktok: { activo: false },
  },
});

describe('IA: clave de Claude', () => {
  it('guarda la clave, la limpia del campo y avisa del reinicio', async () => {
    const calls = stubApi({
      'GET /api/ai/credentials': ok({ configurada: false }),
      'POST /api/ai/credentials': ok({ configurada: true, requiere_reinicio: true }),
    });
    renderWithProviders(<AiCredentialsSection />);
    const user = userEvent.setup();
    expect(await screen.findByText('No configurada')).toBeInTheDocument();
    const field = screen.getByLabelText('Clave de la API de Claude', { selector: 'input' });
    expect(field).toHaveAttribute('type', 'password');
    expect(screen.getByRole('button', { name: 'Quitar clave' })).toBeDisabled();
    await user.type(field, 'corta');
    await user.click(screen.getByRole('button', { name: 'Guardar clave' }));
    expect(await screen.findByText(/Pegue la clave completa/)).toBeInTheDocument();
    await user.clear(field);
    await user.type(field, 'FAKE-clave-de-prueba-123456');
    await user.click(screen.getByRole('button', { name: 'Guardar clave' }));
    expect(await screen.findByText(/Cierre y vuelva a abrir Perchas/)).toBeInTheDocument();
    expect(field).toHaveValue('');
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ api_key: 'FAKE-clave-de-prueba-123456' });
    expect(screen.getByText(/tope de gasto en la consola de Anthropic/)).toBeInTheDocument();
  });

  it('quitar la clave pide el código (428) y reintenta con él', async () => {
    let n = 0;
    const calls = stubApi({
      'GET /api/ai/credentials': ok({ configurada: true }),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 120, donde: 'la ventana negra' }),
      'DELETE /api/ai/credentials': (c) =>
        (c.body as { codigo?: string }).codigo ? ok({ configurada: false }) : (n++, fail(428, 'confirmacion_requerida', 'Falta el código.')),
    });
    renderWithProviders(<AiCredentialsSection />);
    const user = userEvent.setup();
    await screen.findByText('Configurada');
    await user.click(screen.getByRole('button', { name: 'Quitar clave' }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '1234');
    await user.click(within(dlg).getByRole('button', { name: 'Quitar clave' }));
    await waitFor(() => expect(calls.filter((c) => c.method === 'DELETE')).toHaveLength(2));
    expect(n).toBe(1);
    expect((calls.filter((c) => c.method === 'DELETE')[1]?.body as { codigo: string }).codigo).toBe('1234');
  });
});

describe('IA: guardar la clave exige código (F-10)', () => {
  it('reintenta con el código y limpia el campo', async () => {
    const calls = stubApi({
      'GET /api/ai/credentials': ok({ configurada: false }),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 120 }),
      'POST /api/ai/credentials': (c) =>
        (c.body as { codigo?: string }).codigo ? ok({ configurada: true }) : fail(428, 'confirmacion_requerida', 'Falta el código.'),
    });
    renderWithProviders(<AiCredentialsSection />);
    const user = userEvent.setup();
    const field = await screen.findByLabelText('Clave de la API de Claude', { selector: 'input' });
    await user.type(field, 'FAKE-clave-de-prueba-123456');
    await user.click(screen.getByRole('button', { name: 'Guardar clave' }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '123456');
    await user.click(within(dlg).getByRole('button', { name: 'Guardar clave' }));
    await waitFor(() => expect(field).toHaveValue(''));
    expect(calls.filter((c) => c.path === '/api/ai/credentials' && c.method === 'POST').pop()?.body).toMatchObject({ codigo: '123456' });
  });
});

describe('Publicación real por red', () => {
  it('muestra Simulador/Real, el comando exacto y permite volver a simulador', async () => {
    const calls = stubApi({
      'GET /api/real-mode': ok(REAL(true)),
      'POST /api/real-mode/facebook/deactivate': ok(REAL(false)),
    });
    renderWithProviders(<RealModeSection />);
    const user = userEvent.setup();
    const list = await screen.findByRole('list', { name: 'Modo de cada red' });
    expect(within(list).getByText(/desde/)).toBeInTheDocument();
    expect(within(list).getAllByText('Simulador')).toHaveLength(3);
    expect(screen.getByText('scripts\\Activar-ModoReal.ps1 -Red facebook')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /activar/i })).toBeNull();
    await user.click(screen.getByRole('button', { name: /Volver a simulador/ }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByRole('button', { name: 'Volver a simulador' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/real-mode/facebook/deactivate')).toBe(true));
  });
});

describe('Cinta SIMULADOR con modo por red', () => {
  const shell = () =>
    renderWithProviders(
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<h1>Inicio</h1>} />
        </Route>
      </Routes>,
    );

  it('lista las redes en simulador y marca las reales con un indicador aparte', async () => {
    mockViewport(true);
    stubApi({ 'GET /api/real-mode': ok(REAL(true)), 'GET /api/settings': ok({ modo_real: false }) });
    shell();
    const ribbon = await screen.findByTestId('simulator-ribbon');
    await waitFor(() => expect(ribbon).toHaveTextContent(/Instagram, TikTok, WhatsApp asistido/));
    expect(within(ribbon).getByTestId('real-indicator')).toHaveTextContent('REAL: Facebook');
  });

  it('si todas están en real no hay cinta amarilla y se ve el aviso REAL', async () => {
    mockViewport(true);
    const all = { redes: { facebook: { activo: true }, instagram: { activo: true }, whatsapp: { activo: true }, tiktok: { activo: true } } };
    stubApi({ 'GET /api/real-mode': ok(all), 'GET /api/settings': ok({ modo_real: true }) });
    shell();
    expect(await screen.findByTestId('real-ribbon')).toHaveTextContent(/REAL/);
    expect(screen.queryByTestId('simulator-ribbon')).toBeNull();
  });
});

describe('Respaldos: destino e importación', () => {
  const LIST = { items: [{ id: 5, creado_en: '2026-11-25T22:00:00-05:00', tamano_bytes: 2048, valido: null }], total: 1, page: 1, page_size: 50 };

  it('exige 12 caracteres, ofrece destinos sugeridos y valida la ruta propia', async () => {
    const calls = stubApi({
      'GET /api/backups?page_size=50': ok(LIST),
      'GET /api/backups/destinations': ok({ sugeridos: [{ ruta: 'D:\\Respaldos', etiqueta: 'Disco D' }] }),
      'POST /api/backups': (c) =>
        (c.body as { destino?: string }).destino === 'E:\\Nada'
          ? fail(422, 'destino_invalido', 'Esa carpeta no existe o no se puede escribir en ella.')
          : ok({ id: 6, creado_en: '2026-11-27T10:00:00-05:00', tamano_bytes: 1, valido: true }, 201),
    });
    renderWithProviders(<Respaldos />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Crear respaldo ahora' }));
    await user.type(screen.getByLabelText('Frase de paso'), 'once-letras');
    await user.click(screen.getByRole('button', { name: 'Crear respaldo' }));
    expect(await screen.findByText(/al menos 12 caracteres/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Frase de paso'));
    await user.type(screen.getByLabelText('Frase de paso'), 'doce-letras!');
    await user.type(screen.getByLabelText('Repita la frase de paso'), 'doce-letras!');
    await user.click(screen.getByLabelText(/no podré recuperar este respaldo/));
    expect(await screen.findByRole('option', { name: /Disco D/ })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Dónde guardar el respaldo'), '__otra__');
    await user.type(screen.getByLabelText('Ruta completa de la carpeta'), 'relativa');
    await user.click(screen.getByRole('button', { name: 'Crear respaldo' }));
    expect(await screen.findByText(/Escriba una ruta completa/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Ruta completa de la carpeta'));
    await user.type(screen.getByLabelText('Ruta completa de la carpeta'), 'E:\\Nada');
    await user.click(screen.getByRole('button', { name: 'Crear respaldo' }));
    expect((await screen.findAllByText(/no existe o no se puede escribir/)).length).toBeGreaterThan(0);
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1);
  });

  it('importa un respaldo de otro equipo y permite comprobarlo', async () => {
    const calls = stubApi({
      'GET /api/backups?page_size=50': ok(LIST),
      'POST /api/backups/import': ok({ id: 9, creado_en: '2026-11-20T10:00:00-05:00', tamano_bytes: 10, valido: null }, 201),
    });
    renderWithProviders(<Respaldos />);
    const user = userEvent.setup();
    const form = await screen.findByRole('form', { name: 'Importar respaldo de otro equipo' });
    await user.click(within(form).getByRole('button', { name: 'Importar respaldo' }));
    expect(await within(form).findByText(/Elija el archivo/)).toBeInTheDocument();
    await user.upload(within(form).getByLabelText('Archivo del respaldo'), new File(['x'], 'respaldo.perchas'));
    await user.click(within(form).getByRole('button', { name: 'Importar respaldo' }));
    expect(await within(form).findByText(/Respaldo importado/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/backups/import')).toBe(true);
    await user.click(within(form).getByRole('button', { name: 'Comprobar el respaldo importado' }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
  });
});

describe('Campañas: estado y promociones', () => {
  const C = (estado: string) => ({
    items: [{ id: 3, nombre: 'Día de la Madre', inicia: '2026-05-01', termina: '2099-05-10', redes: ['facebook'], estado }],
    total: 1,
    page: 1,
    page_size: 20,
  });
  const PROMOS = [
    { id: 1, titulo: 'Combo', condiciones_autorizadas: 'Solo en tienda', vigente_desde: '2026-01-01T00:00:00-05:00', vigente_hasta: '2026-01-31T00:00:00-05:00', activa: true, vigente_ahora: false },
    { id: 2, titulo: 'Vigente', condiciones_autorizadas: 'Hasta agotar', vigente_desde: '2026-01-01T00:00:00-05:00', vigente_hasta: '2099-01-31T00:00:00-05:00', activa: true, vigente_ahora: true },
  ];

  it('activa una campaña en borrador con PUT {estado}', async () => {
    const calls = stubApi({ 'GET /api/campaigns': ok(C('borrador')), 'PUT /api/campaigns/3': ok({}) });
    renderWithProviders(<Campanas />);
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole('button', { name: /Activar/ }))[0] as HTMLElement);
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ estado: 'activa' }));
  });

  it('finalizar pide confirmación; una activa ofrece pausar', async () => {
    const calls = stubApi({ 'GET /api/campaigns': ok(C('activa')), 'PUT /api/campaigns/3': ok({}) });
    renderWithProviders(<Campanas />);
    const user = userEvent.setup();
    expect((await screen.findAllByRole('button', { name: /Pausar/ })).length).toBeGreaterThan(0);
    await user.click(screen.getAllByRole('button', { name: /Finalizar/ })[0] as HTMLElement);
    const dlg = await screen.findByRole('alertdialog');
    expect(calls.some((c) => c.method === 'PUT')).toBe(false);
    await user.click(within(dlg).getByRole('button', { name: 'Finalizar campaña' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ estado: 'finalizada' }));
  });

  it('lista promociones con aviso de vencidas y crea una nueva con hora de Bogotá', async () => {
    const calls = stubApi({
      'GET /api/campaigns': ok(C('activa')),
      'GET /api/campaigns/3/promotions': ok(PROMOS),
      'POST /api/campaigns/3/promotions': ok(PROMOS[1], 201),
    });
    renderWithProviders(<Campanas />);
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole('button', { name: /Promociones/ }))[0] as HTMLElement);
    expect(await screen.findByText(/Hay 1 promoción vencida/)).toBeInTheDocument();
    expect(screen.getByText(/Vencida/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Nueva promoción' }));
    await user.click(screen.getByRole('button', { name: 'Guardar promoción' }));
    expect(await screen.findByText(/Escriba el nombre de la promoción/)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Nombre de la promoción'), 'Nueva');
    await user.type(screen.getByLabelText('Condiciones autorizadas'), 'Según tienda');
    await user.type(screen.getByLabelText(/Vigente desde/), '2026-12-01T08:00');
    await user.type(screen.getByLabelText(/Vigente hasta/), '2026-12-10T20:00');
    await user.click(screen.getByRole('button', { name: 'Guardar promoción' }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
        titulo: 'Nueva',
        condiciones_autorizadas: 'Según tienda',
        vigente_desde: '2026-12-01T08:00:00-05:00',
        vigente_hasta: '2026-12-10T20:00:00-05:00',
        activa: true,
      }),
    );
  });
});

describe('Calendario: propuestas', () => {
  it('crea un borrador sin descuentos', async () => {
    const calls = stubApi({
      'GET /api/calendar/propuestas': ok({
        items: [{ clave: 'madre', nombre: 'Día de la Madre', fecha: '2027-05-30', publicar_desde: '2027-05-16', anticipacion_dias: 14, categorias_sugeridas: ['Bordados'], verificada: true, nota: 'Solo borrador.' }],
        total: 1,
      }),
      'POST /api/campaigns': ok({ id: 1 }, 201),
    });
    renderWithProviders(<ProposalsSection />);
    const user = userEvent.setup();
    expect(await screen.findByText(/sin descuentos ni/)).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: /Crear borrador/ }));
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({ nombre: 'Día de la Madre', inicia: '2027-05-16', termina: '2027-05-30', estado: 'borrador' }));
    expect(JSON.stringify(calls.find((c) => c.method === 'POST')?.body)).not.toMatch(/porcentaje|precio/);
  });
});

describe('Documento maestro: editores autorizados', () => {
  it('lee y guarda la lista de correos', async () => {
    expect(parseEmails('A@x.co, b@x.co\na@x.co')).toEqual(['a@x.co', 'b@x.co']);
    const calls = stubApi({
      'GET /api/master-document/editors': ok({ correos: ['dueno@correo.com'] }),
      'PUT /api/master-document/editors': ok({ correos: ['dueno@correo.com', 'socia@correo.com'] }),
    });
    renderWithProviders(<EditorsCard />);
    const user = userEvent.setup();
    const area = await screen.findByLabelText(/Correos autorizados/);
    expect(area).toHaveValue('dueno@correo.com');
    expect(screen.getByText(/solo usted \(el dueño\) debería/)).toBeInTheDocument();
    await user.type(area, '{enter}malo');
    await user.click(screen.getByRole('button', { name: 'Guardar editores' }));
    expect(await screen.findByText(/no parece un correo/)).toBeInTheDocument();
    await user.clear(area);
    await user.type(area, 'dueno@correo.com{enter}socia@correo.com');
    await user.click(screen.getByRole('button', { name: 'Guardar editores' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ correos: ['dueno@correo.com', 'socia@correo.com'] }));
  });
});

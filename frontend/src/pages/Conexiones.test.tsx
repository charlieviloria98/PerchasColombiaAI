import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { fail, ok, stubApi } from '../test/api-stub';
import { renderWithProviders } from '../test/utils';
import Conexiones from './Conexiones';

afterEach(() => vi.unstubAllGlobals());

const GOOGLE_OFF = {
  configurada: false,
  conectada: false,
  estado: 'sin_configurar',
  permisos: { drive_lectura: false, drive_archivos: false, calendario: false },
  calendario_solicitado: false,
  funciones_no_disponibles: [],
};
const GOOGLE_ON = {
  ...GOOGLE_OFF,
  configurada: true,
  conectada: true,
  estado: 'conectada',
  permisos: { drive_lectura: true, drive_archivos: true, calendario: false },
  conectada_en: '2026-11-20T10:00:00-05:00',
};
const COMPOSIO_OFF = { configurada: false, alcanzable: null, version_herramientas: '20260101', redes: [{ red: 'FACEBOOK', elegida: false, estado: 'SIN_ELEGIR' }, { red: 'INSTAGRAM', elegida: false, estado: 'SIN_ELEGIR' }] };

function base(extra: Record<string, Response> = {}) {
  return {
    'GET /api/oauth/google/status': ok(GOOGLE_OFF),
    'GET /api/drive/root': ok({ id: null, nombre: null }),
    'GET /api/drive/category-map': ok({ items: {} }),
    'GET /api/composio/status': ok(COMPOSIO_OFF),
    ...extra,
  };
}

describe('Conexiones: Google', () => {
  it('muestra el aviso legal, el estado y guarda las credenciales sin volver a mostrar el secreto', async () => {
    const calls = stubApi(base({ 'POST /api/oauth/google/credentials': ok({ configurada: true }) }));
    renderWithProviders(<Conexiones />);
    expect(await screen.findByText('Conectar Google Drive y Calendar')).toBeInTheDocument();
    expect(await screen.findByText(/Sin configurar/)).toBeInTheDocument();
    const secret = screen.getByLabelText('Secreto de cliente');
    expect(secret).toHaveAttribute('type', 'password');
    const user = userEvent.setup();
    // validación: campos cortos
    await user.click(screen.getByRole('button', { name: 'Guardar credenciales' }));
    expect(await screen.findByText(/ID de cliente completo/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
    await user.type(screen.getByLabelText('ID de cliente'), '1234567890-abc.apps.googleusercontent.com');
    await user.type(secret, 'FAKE-secreto-de-prueba');
    await user.click(screen.getByRole('button', { name: 'Guardar credenciales' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/oauth/google/credentials')?.body).toEqual({ client_id: '1234567890-abc.apps.googleusercontent.com', client_secret: 'FAKE-secreto-de-prueba' }));
    await waitFor(() => expect(screen.getByLabelText('Secreto de cliente')).toHaveValue(''));
  });

  it('conecta con /start (con calendario si se pide) y abre la pestaña de Google', async () => {
    const open = vi.fn();
    vi.stubGlobal('open', open);
    const calls = stubApi(base({
      'GET /api/oauth/google/status': ok({ ...GOOGLE_OFF, configurada: true, estado: 'sin_conectar' }),
      'GET /api/oauth/google/start?calendar=true': ok({ url: 'https://accounts.google.com/o/oauth2/v2/auth?x=1', expira_en_segundos: 600 }),
    }));
    renderWithProviders(<Conexiones />);
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText(/También conectar Google Calendar/));
    await user.click(screen.getByRole('button', { name: 'Conectar con Google' }));
    await waitFor(() => expect(open).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/v2/auth?x=1', '_blank', 'noopener,noreferrer'));
    expect(calls.some((c) => c.path === '/api/oauth/google/start?calendar=true')).toBe(true);
  });

  it('desconecta con confirmación y puede borrar las credenciales', async () => {
    const calls = stubApi(base({
      'GET /api/oauth/google/status': ok(GOOGLE_ON),
      'POST /api/oauth/google/disconnect': ok({ desconectada: true, revocada_en_google: true, aviso: null }),
    }));
    renderWithProviders(<Conexiones />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Desconectar Google' }));
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByLabelText(/también borrar el ID y el secreto/i));
    await user.click(within(dlg).getByRole('button', { name: 'Desconectar' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/oauth/google/disconnect')?.body).toEqual({ borrar_credenciales: true }));
  });

  it('muestra un mensaje claro si el servicio no existe (404) o falla (500)', async () => {
    stubApi({});
    const { unmount } = renderWithProviders(<Conexiones />);
    expect(await screen.findByText('La conexión con Google aún no está disponible')).toBeInTheDocument();
    unmount();
    stubApi({ 'GET /api/oauth/google/status': fail(500, 'x', 'Algo falló del lado del programa.') });
    renderWithProviders(<Conexiones />);
    expect(await screen.findByText('Algo falló del lado del programa.')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Intentar de nuevo' }).length).toBeGreaterThan(0);
  });
});

describe('Conexiones: carpeta raíz y mapa', () => {
  it('navega Drive con modo=seleccion y elige la carpeta raíz', async () => {
    const calls = stubApi(base({
      'GET /api/drive/folders?modo=seleccion&padre=root&page_size=100': ok({ items: [{ id: 'f-1', nombre: 'Publicidad', ruta: '/Publicidad', archivos: 12 }], total: 1, page: 1, page_size: 100 }),
      'GET /api/drive/folders?modo=seleccion&padre=f-1&page_size=100': ok({ items: [], total: 0, page: 1, page_size: 100 }),
      'PUT /api/drive/root': ok({ id: 'f-1', nombre: 'Publicidad' }),
    }));
    renderWithProviders(<Conexiones />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Elegir carpeta raíz' }));
    await user.click(await screen.findByRole('button', { name: /Abrir/ }));
    expect(await screen.findByText('Esta carpeta está vacía')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Elegir esta carpeta: Publicidad/ }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT' && c.path === '/api/drive/root')?.body).toEqual({ folder_id: 'f-1' }));
  });

  it('valida y guarda el mapa de categorías', async () => {
    const calls = stubApi(base({
      'GET /api/drive/category-map': ok({ items: { Dotaciones: 'dotaciones' } }),
      'PUT /api/drive/category-map': ok({ items: { Dotaciones: 'dotaciones', Bordados: 'bordados' } }),
    }));
    renderWithProviders(<Conexiones />);
    const user = userEvent.setup();
    await screen.findByDisplayValue('Dotaciones');
    await user.click(screen.getByRole('button', { name: 'Agregar fila' }));
    await user.type(screen.getByLabelText('Carpeta de Drive 2'), 'Bordados');
    await user.type(screen.getByLabelText('Categoría 2'), 'Bordados Finos');
    await user.click(screen.getByRole('button', { name: 'Guardar mapa' }));
    expect(await screen.findByText(/minúsculas sin tildes/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Categoría 2'));
    await user.type(screen.getByLabelText('Categoría 2'), 'bordados');
    await user.click(screen.getByRole('button', { name: 'Guardar mapa' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT' && c.path === '/api/drive/category-map')?.body).toEqual({ items: { Dotaciones: 'dotaciones', Bordados: 'bordados' } }));
  });
});

describe('Conexiones: Composio', () => {
  it('muestra el aviso P-29, exige aceptarlo y la clave es de tipo password', async () => {
    const calls = stubApi(base({ 'POST /api/composio/credentials': ok({ configurada: true }) }));
    renderWithProviders(<Conexiones />);
    expect(await screen.findByText('Antes de conectar Composio')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Ver política de privacidad' })[0]).toHaveAttribute('href', '/privacidad');
    const key = await screen.findByLabelText('Clave de API de Composio');
    expect(key).toHaveAttribute('type', 'password');
    const user = userEvent.setup();
    await user.type(key, 'clave-de-prueba');
    await user.click(within(screen.getByRole('form', { name: 'Formulario de la clave de Composio' })).getByRole('button', { name: 'Guardar clave' }));
    expect(await screen.findByText(/Marque la casilla/)).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/api/composio/credentials')).toBe(false);
    await user.click(screen.getByLabelText(/Entiendo y acepto que Composio guarda estos datos/));
    await user.click(within(screen.getByRole('form', { name: 'Formulario de la clave de Composio' })).getByRole('button', { name: 'Guardar clave' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/composio/credentials')?.body).toEqual({ api_key: 'clave-de-prueba' }));
    await waitFor(() => expect(screen.getByLabelText('Clave de API de Composio')).toHaveValue(''));
  });

  it('elige la página de Facebook y el ig_user_id y guarda con PUT /accounts', async () => {
    const calls = stubApi(base({
      'GET /api/composio/status': ok({ ...COMPOSIO_OFF, configurada: true, alcanzable: true }),
      'GET /api/composio/accounts': ok({
        cuentas: [
          { id: 'ca_fb1', red: 'FACEBOOK', estado: 'ACTIVE', activa: true, etiqueta: 'Perchas FB', destinos: [{ id: '1234567890', nombre: 'Perchas Colombia' }] },
          { id: 'ca_ig1', red: 'INSTAGRAM', estado: 'ACTIVE', activa: true, etiqueta: 'Perchas IG', destinos: [{ id: '17841400000', nombre: 'perchas_co' }] },
        ],
      }),
      'PUT /api/composio/accounts': ok({ ...COMPOSIO_OFF, configurada: true }),
    }));
    renderWithProviders(<Conexiones />);
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText('Cuenta de Facebook en Composio'), 'ca_fb1');
    await user.selectOptions(screen.getByLabelText('Página de Facebook'), '1234567890');
    await user.selectOptions(screen.getByLabelText('Cuenta de Instagram en Composio'), 'ca_ig1');
    await user.selectOptions(screen.getByLabelText('Cuenta de Instagram (ig_user_id)'), '17841400000');
    await user.click(screen.getByRole('button', { name: 'Guardar elección' }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === 'PUT' && c.path === '/api/composio/accounts')?.body).toEqual({
        facebook: { connected_account_id: 'ca_fb1', target_id: '1234567890', etiqueta: 'Perchas FB' },
        instagram: { connected_account_id: 'ca_ig1', target_id: '17841400000', etiqueta: 'Perchas IG' },
      }),
    );
  });

  it('desconecta con confirmación y muestra la nota de revocación', async () => {
    const calls = stubApi(base({
      'GET /api/composio/status': ok({ ...COMPOSIO_OFF, configurada: true, alcanzable: true }),
      'GET /api/composio/accounts': ok({ cuentas: [] }),
      'POST /api/composio/disconnect': ok({ desconectada: true, nota: 'Elimine la clave en Composio.' }),
    }));
    renderWithProviders(<Conexiones />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Desconectar Composio' }));
    const dlg = await screen.findByRole('alertdialog');
    expect(dlg).toHaveTextContent(/elimine también la clave en Composio/i);
    await user.click(within(dlg).getByRole('button', { name: 'Desconectar' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/composio/disconnect')).toBe(true));
    expect(await screen.findByText('Elimine la clave en Composio.')).toBeInTheDocument();
  });
});

describe('Conexiones: multicliente', () => {
  const me = (id: number, nombre: string) =>
    ok({ usuario: { correo: 'a@b.co', nombre: null, rol: 'admin' }, cliente_activo: { id, nombre, estado: 'activo', operativo: true }, clientes: [] });

  it('en el panel de otro negocio avisa que las conexiones son de ese negocio', async () => {
    stubApi(base({ 'GET /api/auth/me': me(2, 'Tienda') }));
    renderWithProviders(<Conexiones />);
    expect(await screen.findByText(/Estas conexiones son de este negocio/)).toBeInTheDocument();
  });

  it('en Perchas no muestra ese aviso', async () => {
    stubApi(base({ 'GET /api/auth/me': me(1, 'Perchas Colombia') }));
    renderWithProviders(<Conexiones />);
    await screen.findByRole('heading', { name: 'Conexiones' });
    await waitFor(() => expect(screen.queryByText(/Estas conexiones son de este negocio/)).not.toBeInTheDocument());
  });
});
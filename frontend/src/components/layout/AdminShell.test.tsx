import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import type { ClientesResponse, Sesion } from '../../api/auth';
import App from '../../App';
import { ok, stubApi } from '../../test/api-stub';
import { mockViewport, renderWithProviders } from '../../test/utils';

afterEach(() => {
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
});

const PERCHAS = { id: 1, nombre: 'Perchas Colombia', estado: 'activo' as const, operativo: true };
const TIENDA = { id: 2, nombre: 'Tienda Dos', estado: 'activo' as const, operativo: true };

function sesion(rol: 'admin' | 'cliente', cliente: Sesion['cliente_activo'] = PERCHAS, emergencia = false): Sesion {
  return {
    usuario: { correo: 'redxoria@gmail.com', nombre: 'Dueño', rol },
    emergencia,
    cliente_activo: cliente,
  };
}

const LISTA: ClientesResponse = {
  clientes: [
    { ...PERCHAS, usuarios: [] },
    {
      ...TIENDA,
      usuarios: [{ id: 3, correo: 'tienda@gmail.com', nombre: null, rol: 'cliente', activo: true, ultimo_acceso: null }],
    },
    { id: 3, nombre: 'Café Tres', estado: 'suspendido', operativo: true, usuarios: [] },
  ],
  administradores: [{ id: 1, correo: 'redxoria@gmail.com', nombre: 'Dueño', rol: 'admin', activo: true, ultimo_acceso: null }],
};

async function expectAdminView() {
  expect(await screen.findByRole('heading', { name: 'Negocios' })).toBeInTheDocument();
  expect(await screen.findByRole('heading', { name: 'Tienda Dos' })).toBeInTheDocument();
  expect(screen.getByRole('banner')).toHaveTextContent('Administración');
  // Armazón propio: sin el menú lateral ni la navegación del panel de un negocio.
  expect(screen.queryByRole('complementary', { name: 'Menú lateral' })).toBeNull();
  expect(screen.queryByRole('navigation', { name: 'Principal' })).toBeNull();
}

/** Nada de la administración de la plataforma dentro del panel de un negocio. */
function expectNoPlatformAdmin() {
  expect(screen.queryByRole('heading', { name: 'Negocios' })).toBeNull();
  expect(screen.queryByRole('button', { name: 'Nuevo negocio' })).toBeNull();
  expect(screen.queryByRole('heading', { name: 'Inicio de sesión con Google' })).toBeNull();
  expect(screen.queryByRole('heading', { name: 'Administradores de la plataforma' })).toBeNull();
  expect(screen.queryByRole('link', { name: 'Panel de negocios' })).toBeNull();
  const menu = screen.getByRole('navigation', { name: 'Principal' });
  expect(within(menu).queryByText('Administración')).toBeNull();
}

describe('Vista exclusiva del administrador de la plataforma', () => {
  it('al iniciar sesión el superadministrador aterriza en Administración, no en un negocio', async () => {
    mockViewport(true);
    stubApi({ 'GET /api/auth/me': ok(sesion('admin')), 'GET /api/admin/clientes': ok(LISTA) });
    renderWithProviders(<App />);
    await expectAdminView();
    expect(screen.getByRole('button', { name: 'Nuevo negocio' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Inicio de sesión con Google' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Administradores de la plataforma' })).toBeInTheDocument();
    expect(screen.queryByText('Viendo como')).toBeNull();
  });

  it('lista los negocios con su estado, personas y la acción «Entrar como administrador»', async () => {
    mockViewport(true);
    stubApi({ 'GET /api/auth/me': ok(sesion('admin')), 'GET /api/admin/clientes': ok(LISTA) });
    renderWithProviders(<App />, '/admin');
    await expectAdminView();
    const lista = screen.getByRole('region', { name: 'Lista de negocios' });
    expect(within(lista).getByRole('heading', { name: 'Perchas Colombia' })).toBeInTheDocument();
    expect(within(lista).getByRole('heading', { name: 'Café Tres' })).toBeInTheDocument();
    expect(within(lista).getAllByText('Activo')).toHaveLength(2);
    expect(within(lista).getByText('Suspendido')).toBeInTheDocument();
    expect(within(lista).getByText('tienda@gmail.com')).toBeInTheDocument();
    expect(within(lista).getByRole('button', { name: 'Entrar como administrador a Tienda Dos' })).toBeInTheDocument();
    // Un negocio suspendido se reactiva antes de entrar a su panel.
    expect(within(lista).queryByRole('button', { name: 'Entrar como administrador a Café Tres' })).toBeNull();
    expect(within(lista).getByRole('button', { name: 'Reactivar' })).toBeInTheDocument();
  });

  it('el acceso de emergencia también aterriza en Administración', async () => {
    mockViewport(true);
    stubApi({ 'GET /api/auth/me': ok(sesion('admin', PERCHAS, true)), 'GET /api/admin/clientes': ok(LISTA) });
    renderWithProviders(<App />);
    await expectAdminView();
    expect(screen.getByRole('banner')).toHaveTextContent('Acceso de emergencia (administrador)');
  });

  it('la dirección anterior /clientes lleva a Administración', async () => {
    mockViewport(true);
    stubApi({ 'GET /api/auth/me': ok(sesion('admin')), 'GET /api/admin/clientes': ok(LISTA) });
    renderWithProviders(<App />, '/clientes');
    await expectAdminView();
  });

  it('entra como administrador a un negocio («Viendo como») y vuelve a Administración', async () => {
    mockViewport(true);
    let current = sesion('admin');
    const calls = stubApi({
      'GET /api/auth/me': () => ok(current),
      'GET /api/admin/clientes': () => ok(LISTA),
      'POST /api/auth/cliente-activo': (call) => {
        current = sesion('admin', (call.body as { cliente_id: number }).cliente_id === 2 ? TIENDA : PERCHAS);
        return ok(current);
      },
    });
    renderWithProviders(<App />);
    await expectAdminView();

    fireEvent.click(screen.getByRole('button', { name: 'Entrar como administrador a Tienda Dos' }));
    const bar = await screen.findByText('Viendo como');
    await waitFor(() => expect(calls.find((c) => c.path === '/api/auth/cliente-activo')?.body).toEqual({ cliente_id: 2 }));
    expect(bar.parentElement).toHaveTextContent('Tienda Dos');
    expect(screen.getByRole('complementary', { name: 'Menú lateral' })).toBeInTheDocument();
    expectNoPlatformAdmin();

    // La paleta Cmd+K del panel no lista ni cambia negocios: solo ofrece volver a Administración.
    fireEvent.keyDown(document, { key: 'k', ctrlKey: true });
    const palette = await screen.findByRole('dialog', { name: 'Buscar en REDXORIA' });
    expect(within(palette).queryByRole('group', { name: 'Negocios' })).toBeNull();
    expect(within(palette).queryByText('Panel de negocios')).toBeNull();
    expect(within(palette).queryByText(/Entrar a /)).toBeNull();
    expect(within(palette).getByText('Volver a Administración')).toBeInTheDocument();
    fireEvent.keyDown(document, { key: 'Escape' });

    fireEvent.click(screen.getByRole('link', { name: 'Volver a Administración' }));
    await expectAdminView();
    // Tras volver, recargar «/» no reabre el negocio: se aterriza de nuevo en Administración.
    expect(window.sessionStorage.length).toBe(0);
  });
});

describe('Panel de un negocio (personas del negocio)', () => {
  it('una persona cliente que abre /admin vuelve a su panel y no ve administración', async () => {
    mockViewport(true);
    const calls = stubApi({ 'GET /api/auth/me': ok(sesion('cliente', TIENDA)) });
    renderWithProviders(<App />, '/admin');
    expect(await screen.findByRole('complementary', { name: 'Menú lateral' })).toBeInTheDocument();
    expectNoPlatformAdmin();
    expect(screen.queryByText('Viendo como')).toBeNull();
    expect(calls.some((c) => c.path.startsWith('/api/admin/'))).toBe(false);
  });

  it('una persona cliente aterriza en su panel, sin vuelta a Administración', async () => {
    mockViewport(true);
    stubApi({ 'GET /api/auth/me': ok(sesion('cliente', TIENDA)) });
    renderWithProviders(<App />);
    expect(await screen.findByRole('complementary', { name: 'Menú lateral' })).toBeInTheDocument();
    expectNoPlatformAdmin();
    expect(screen.queryByRole('link', { name: 'Volver a Administración' })).toBeNull();
  });
});

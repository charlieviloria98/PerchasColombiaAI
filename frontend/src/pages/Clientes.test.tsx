import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { markViewingAs } from '../api/auth';
import type { ClientesResponse, Sesion } from '../api/auth';
import { navGroupsFor } from '../components/layout/nav';
import { AppShell } from '../components/layout/AppShell';
import { UserMenu } from '../components/layout/UserMenu';
import { fail, ok, stubApi } from '../test/api-stub';
import { mockViewport, renderWithProviders } from '../test/utils';
import Clientes from './Negocios';

afterEach(() => {
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
});

const PERCHAS = { id: 1, nombre: 'Perchas Colombia', estado: 'activo' as const, operativo: true };

function sesion(rol: 'admin' | 'cliente', cliente: Sesion['cliente_activo'] = PERCHAS): Sesion {
  return {
    usuario: { correo: 'dueno@gmail.com', nombre: 'Carlos Dueño', rol },
    emergencia: false,
    cliente_activo: cliente,
  };
}

const LISTA: ClientesResponse = {
  clientes: [
    {
      ...PERCHAS,
      usuarios: [
        { id: 2, correo: 'perchas@gmail.com', nombre: null, rol: 'cliente', activo: true, ultimo_acceso: null },
      ],
    },
    { id: 2, nombre: 'Tienda Dos', estado: 'activo', operativo: false, usuarios: [] },
  ],
  administradores: [
    { id: 1, correo: 'dueno@gmail.com', nombre: 'Carlos', rol: 'admin', activo: true, ultimo_acceso: null },
  ],
};

describe('Menú según el rol', () => {
  // Antes el admin tenía «Panel de negocios» (/clientes) en este menú; ahora la administración de la
  // plataforma vive aparte (/admin) y el menú del panel de un negocio no la muestra a nadie.
  it('el cliente no ve Conexiones ni Respaldos; el admin sí; nadie ve administración de la plataforma', () => {
    const cliente = navGroupsFor(false).flatMap((g) => g.items.map((i) => i.path));
    expect(cliente).not.toContain('/conexiones');
    expect(cliente).not.toContain('/respaldos');
    expect(cliente).toContain('/aprobaciones');
    const admin = navGroupsFor(true).flatMap((g) => g.items.map((i) => i.path));
    expect(admin).toEqual(expect.arrayContaining(['/conexiones', '/respaldos']));
    for (const paths of [cliente, admin]) {
      expect(paths).not.toContain('/clientes');
      expect(paths).not.toContain('/admin');
    }
    expect(navGroupsFor(true).map((g) => g.label)).not.toContain('Administración');
  });
});

describe('Pantalla Clientes', () => {
  it('lista clientes, personas con acceso y administradores', async () => {
    stubApi({ 'GET /api/admin/clientes': ok(LISTA), 'GET /api/auth/me': ok(sesion('admin')) });
    renderWithProviders(<Clientes />);
    expect(await screen.findByRole('heading', { name: 'Perchas Colombia' })).toBeInTheDocument();
    expect(screen.getByText('perchas@gmail.com')).toBeInTheDocument();
    expect(screen.getByText('En preparación')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Administradores de la plataforma' })).toBeInTheDocument();
  });

  it('crea un cliente con el nombre escrito', async () => {
    const calls = stubApi({
      'GET /api/admin/clientes': ok(LISTA),
      'GET /api/auth/me': ok(sesion('admin')),
      'POST /api/admin/clientes': ok({ id: 3, nombre: 'Nueva', estado: 'activo', operativo: false, usuarios: [] }, 201),
    });
    renderWithProviders(<Clientes />);
    await screen.findByRole('heading', { name: 'Perchas Colombia' });
    // El formulario vive en el panel lateral «Nuevo negocio» (docs/DISENO-REDXORIA.md 8.3).
    fireEvent.click(screen.getByRole('button', { name: 'Nuevo negocio' }));
    expect(screen.getByRole('dialog', { name: 'Nuevo negocio' })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Nombre del negocio'), { target: { value: 'Nueva' } });
    fireEvent.click(screen.getByRole('button', { name: 'Crear cliente' }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === 'POST' && c.path === '/api/admin/clientes')).toBe(true),
    );
    const post = calls.find((c) => c.method === 'POST' && c.path === '/api/admin/clientes');
    expect(post?.body).toEqual({ nombre: 'Nueva' });
  });

  it('valida el correo antes de dar acceso', async () => {
    const calls = stubApi({ 'GET /api/admin/clientes': ok(LISTA), 'GET /api/auth/me': ok(sesion('admin')) });
    renderWithProviders(<Clientes />);
    await screen.findByRole('heading', { name: 'Perchas Colombia' });
    const form = screen.getByRole('form', { name: 'Dar acceso a Tienda Dos' });
    const input = form.querySelector('input[type="email"]') as HTMLInputElement;
    fireEvent.change(input, { target: { value: 'no-es-correo' } });
    fireEvent.submit(form);
    expect(await screen.findByText(/Escriba un correo válido/)).toBeInTheDocument();
    expect(calls.some((c) => c.path.includes('/usuarios'))).toBe(false);
  });
});

describe('Suspender un negocio', () => {
  it('con un programa que guarda el motivo, lo envía junto con la suspensión', async () => {
    const CON_MOTIVO: ClientesResponse = {
      ...LISTA,
      clientes: LISTA.clientes.map((c) => ({ ...c, motivo: null })),
    };
    const calls = stubApi({
      'GET /api/admin/clientes': ok(CON_MOTIVO),
      'GET /api/auth/me': ok(sesion('admin')),
      'PATCH /api/admin/clientes/2': ok({ ...CON_MOTIVO.clientes[1], estado: 'suspendido' }),
    });
    renderWithProviders(<Clientes />);
    await screen.findByRole('heading', { name: 'Tienda Dos' });
    fireEvent.click(screen.getAllByRole('button', { name: 'Suspender acceso' })[1]!);
    await screen.findByRole('alertdialog', { name: '¿Suspender el acceso de Tienda Dos?' });
    fireEvent.change(screen.getByLabelText('Motivo (lo verá la persona)'), { target: { value: 'Pago pendiente' } });
    fireEvent.click(screen.getByRole('button', { name: 'Suspender' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ estado: 'suspendido', motivo: 'Pago pendiente' });
  });

  it('con un programa que no guarda el motivo, no pide ni envía motivo', async () => {
    const calls = stubApi({
      'GET /api/admin/clientes': ok(LISTA),
      'GET /api/auth/me': ok(sesion('admin')),
      'PATCH /api/admin/clientes/2': ok({ ...LISTA.clientes[1], estado: 'suspendido' }),
    });
    renderWithProviders(<Clientes />);
    await screen.findByRole('heading', { name: 'Tienda Dos' });
    fireEvent.click(screen.getAllByRole('button', { name: 'Suspender acceso' })[1]!);
    await screen.findByRole('alertdialog', { name: '¿Suspender el acceso de Tienda Dos?' });
    expect(screen.queryByLabelText('Motivo (lo verá la persona)')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Suspender' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ estado: 'suspendido' });
  });
});

describe('Borrar un cliente', () => {
  const SUSPENDIDA: ClientesResponse = {
    ...LISTA,
    clientes: [LISTA.clientes[0]!, { id: 2, nombre: 'Tienda Dos', estado: 'suspendido', operativo: true, usuarios: [] }],
  };

  it('solo un cliente suspendido (nunca Perchas) muestra «Borrar cliente»', async () => {
    stubApi({ 'GET /api/admin/clientes': ok(LISTA), 'GET /api/auth/me': ok(sesion('admin')) });
    renderWithProviders(<Clientes />);
    await screen.findByRole('heading', { name: 'Tienda Dos' });
    expect(screen.queryByRole('button', { name: 'Borrar cliente' })).not.toBeInTheDocument();
  });

  it('pide escribir el nombre y envía el borrado', async () => {
    const calls = stubApi({
      'GET /api/admin/clientes': ok(SUSPENDIDA),
      'GET /api/auth/me': ok(sesion('admin')),
      'DELETE /api/admin/clientes/2': new Response(null, { status: 204 }),
    });
    renderWithProviders(<Clientes />);
    fireEvent.click(await screen.findByRole('button', { name: 'Borrar cliente' }));
    const dialog = await screen.findByRole('alertdialog', { name: '¿Borrar Tienda Dos y todos sus datos?' });
    expect(dialog).toHaveTextContent('No se puede deshacer');
    const confirmar = screen.getByRole('button', { name: 'Borrar para siempre' });
    expect(confirmar).toBeDisabled();
    const campo = screen.getByLabelText('Para continuar, escriba Tienda Dos');
    expect(campo).toHaveAttribute('autocapitalize', 'off');
    fireEvent.change(campo, { target: { value: 'Tienda Dos' } });
    fireEvent.click(confirmar);
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true));
    const del = calls.find((c) => c.method === 'DELETE');
    expect(del?.path).toBe('/api/admin/clientes/2');
    expect(del?.body).toEqual({ nombre: 'Tienda Dos' });
  });
});

describe('Inicio de sesión con Google (credenciales de la plataforma)', () => {
  const GOOGLE = {
    configurada: false,
    conectada: false,
    estado: 'sin_configurar',
    permisos: { drive_lectura: false, drive_archivos: false, calendario: false },
    calendario_solicitado: false,
    funciones_no_disponibles: [],
  };

  it('muestra el estado, las 2 URI de redirección y guarda por la ruta de la plataforma sin conservar el secreto', async () => {
    const calls = stubApi({
      'GET /api/admin/clientes': ok(LISTA),
      'GET /api/auth/me': ok(sesion('admin')),
      'GET /api/admin/google/status': ok(GOOGLE),
      'POST /api/admin/google/credentials': ok({ configurada: true }),
    });
    renderWithProviders(<Clientes />);
    expect(await screen.findByRole('heading', { name: 'Inicio de sesión con Google' })).toBeInTheDocument();
    expect(await screen.findByText(/Sin configurar: falta guardar/)).toBeInTheDocument();
    const origin = window.location.origin;
    expect(screen.getByText(`${origin}/api/auth/google/callback`)).toBeInTheDocument();
    expect(screen.getByText(`${origin}/api/oauth/google/callback`)).toBeInTheDocument();
    const secret = screen.getByLabelText('Secreto de cliente');
    expect(secret).toHaveAttribute('type', 'password');
    expect(secret).toHaveAttribute('autocomplete', 'off');
    fireEvent.click(screen.getByRole('button', { name: 'Guardar credenciales' }));
    expect(await screen.findByText(/ID de cliente completo/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
    fireEvent.change(screen.getByLabelText('ID de cliente'), { target: { value: '1234567890-abc.apps.googleusercontent.com' } });
    fireEvent.change(secret, { target: { value: 'FAKE-secreto-de-prueba' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar credenciales' }));
    await waitFor(() =>
      expect(calls.find((c) => c.path === '/api/admin/google/credentials')?.body).toEqual({
        client_id: '1234567890-abc.apps.googleusercontent.com',
        client_secret: 'FAKE-secreto-de-prueba',
      }),
    );
    await waitFor(() => expect(screen.getByLabelText('Secreto de cliente')).toHaveValue(''));
    expect(calls.some((c) => c.path === '/api/oauth/google/credentials')).toBe(false);
  });

  it('copia una URI de redirección', async () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
    stubApi({
      'GET /api/admin/clientes': ok(LISTA),
      'GET /api/auth/me': ok(sesion('admin')),
      'GET /api/admin/google/status': ok({ ...GOOGLE, configurada: true, estado: 'sin_conectar' }),
    });
    renderWithProviders(<Clientes />);
    expect(await screen.findByText(/Configurado: se puede entrar con Google/)).toBeInTheDocument();
    const uri = `${window.location.origin}/api/auth/google/callback`;
    fireEvent.click(screen.getByRole('button', { name: `Copiar ${uri}` }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(uri));
  });
});

describe('Armazón del panel con sesión', () => {
  it('un cliente en preparación ve el aviso y no el panel', async () => {
    mockViewport(true);
    stubApi({
      'GET /api/auth/me': ok(sesion('cliente', { id: 2, nombre: 'Tienda Dos', estado: 'activo', operativo: false })),
    });
    renderWithProviders(
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<p>Contenido del panel</p>} />
        </Route>
      </Routes>,
    );
    expect(await screen.findByRole('heading', { name: 'Tienda Dos está en preparación' })).toBeInTheDocument();
    expect(screen.queryByText('Contenido del panel')).not.toBeInTheDocument();
  });

  it('un cliente que abre una sección del administrador ve el bloqueo', async () => {
    mockViewport(true);
    stubApi({ 'GET /api/auth/me': ok(sesion('cliente')) });
    renderWithProviders(
      <Routes>
        <Route element={<AppShell />}>
          <Route path="conexiones" element={<p>Claves secretas</p>} />
        </Route>
      </Routes>,
      '/conexiones',
    );
    expect(await screen.findByRole('heading', { name: 'Sección del administrador' })).toBeInTheDocument();
    expect(screen.queryByText('Claves secretas')).not.toBeInTheDocument();
  });

  // El admin solo ve el panel de un negocio si lo eligió («Entrar como administrador»): sin esa
  // elección aterriza en /admin (ver AdminShell.test.tsx).
  it('el administrador que entró como administrador ve qué negocio está mirando', async () => {
    mockViewport(true);
    markViewingAs(PERCHAS.id);
    stubApi({ 'GET /api/auth/me': ok(sesion('admin')) });
    renderWithProviders(
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<p>Contenido del panel</p>} />
        </Route>
      </Routes>,
    );
    expect(await screen.findByText('Viendo como')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Volver a Administración' })).toHaveAttribute('href', '/admin');
    expect(screen.getByText('Contenido del panel')).toBeInTheDocument();
  });

  it('sin el servicio de sesión (programa anterior) el panel funciona como antes', async () => {
    mockViewport(true);
    stubApi({ 'GET /api/auth/me': fail(404, 'no_encontrado', 'No existe.') });
    renderWithProviders(
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<p>Contenido del panel</p>} />
        </Route>
      </Routes>,
    );
    expect(await screen.findByText('Contenido del panel')).toBeInTheDocument();
  });
});

describe('Cuenta suspendida', () => {
  it('una persona de un negocio suspendido ve la pantalla de pausa con el motivo', async () => {
    mockViewport(true);
    stubApi({
      'GET /api/auth/me': ok(
        sesion('cliente', { id: 2, nombre: 'Tienda Dos', estado: 'suspendido', operativo: true, motivo: 'Pago pendiente' }),
      ),
    });
    renderWithProviders(
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<p>Contenido del panel</p>} />
        </Route>
      </Routes>,
    );
    expect(await screen.findByRole('heading', { name: 'Cuenta suspendida' })).toBeInTheDocument();
    expect(screen.getByText(/El acceso de Tienda Dos está en pausa/)).toBeInTheDocument();
    expect(screen.getByText('Motivo: Pago pendiente')).toBeInTheDocument();
    expect(screen.queryByText('Contenido del panel')).not.toBeInTheDocument();
  });
});

describe('Menú de la cuenta', () => {
  it('muestra la persona y cierra la sesión', async () => {
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    const calls = stubApi({ 'GET /api/auth/me': ok(sesion('admin')), 'POST /api/auth/logout': ok({ ok: true }) });
    renderWithProviders(<UserMenu />);
    fireEvent.click(await screen.findByRole('button', { name: 'Cuenta: Carlos Dueño' }));
    expect(screen.getByText('Administrador de la plataforma')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cerrar sesión' }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith('/login?error=sesion_cerrada'));
    expect(calls.some((c) => c.method === 'POST' && c.path === '/api/auth/logout')).toBe(true);
  });
});

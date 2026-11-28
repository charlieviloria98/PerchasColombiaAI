import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { fail, ok, stubApi } from '../test/api-stub';
import { mockViewport, renderWithProviders } from '../test/utils';
import { AppShell } from '../components/layout/AppShell';
import { Route, Routes } from 'react-router-dom';
import Competidores from './Competidores';
import Notificaciones from './Notificaciones';
import Privacidad from './Privacidad';
import Prioridades from './Prioridades';
import Redes from './Redes';
import Respaldos from './Respaldos';

afterEach(() => vi.unstubAllGlobals());

/* ---------------- Competidores ---------------- */
describe('Competidores', () => {
  const LIST = { items: [{ id: 1, nombre: 'Bordados Caribe', enlace: 'https://ejemplo.co/bc', nota: 'Precios bajos', red: 'instagram', origen: 'manual' }], total: 1, page: 1, page_size: 100 };

  it('lista, valida el formulario y crea un competidor', async () => {
    const calls = stubApi({ 'GET /api/competitors?page_size=100': ok(LIST), 'POST /api/competitors': ok({ id: 2, nombre: 'Nuevo', origen: 'manual' }, 201) });
    renderWithProviders(<Competidores />);
    const user = userEvent.setup();
    expect(await screen.findByRole('list', { name: 'Competidores registrados' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Agregar competidor' }));
    expect(await screen.findByText('Escriba el nombre del negocio competidor.')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Nombre del negocio'), 'Nuevo');
    await user.type(screen.getByLabelText(/Enlace público/), 'no-es-un-enlace');
    await user.click(screen.getByRole('button', { name: 'Agregar competidor' }));
    expect(await screen.findByText(/empezando por https/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(/Enlace público/));
    await user.click(screen.getByRole('button', { name: 'Agregar competidor' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ nombre: 'Nuevo', enlace: null, nota: null, red: null, origen: 'manual' }));
  });

  it('edita con PUT y elimina tras confirmar', async () => {
    const calls = stubApi({
      'GET /api/competitors?page_size=100': ok(LIST),
      'PUT /api/competitors/1': ok({ ...LIST.items[0], nombre: 'Bordados Caribe SAS' }),
      'DELETE /api/competitors/1': new Response(null, { status: 204 }),
    });
    renderWithProviders(<Competidores />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Editar Bordados Caribe/ }));
    const name = await screen.findByDisplayValue('Bordados Caribe');
    await user.type(name, ' SAS');
    await user.click(screen.getByRole('button', { name: 'Guardar cambios' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toMatchObject({ nombre: 'Bordados Caribe SAS', red: 'instagram' }));
    await user.click(await screen.findByRole('button', { name: /Eliminar Bordados Caribe/ }));
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Eliminar' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.path === '/api/competitors/1')).toBe(true));
  });

  it('estado vacío y servicio no conectado', async () => {
    stubApi({ 'GET /api/competitors?page_size=100': ok({ items: [], total: 0, page: 1, page_size: 100 }) });
    const { unmount } = renderWithProviders(<Competidores />);
    expect(await screen.findByText('Todavía no hay competidores')).toBeInTheDocument();
    unmount();
    stubApi({});
    renderWithProviders(<Competidores />);
    expect(await screen.findByText('La competencia aún no está conectada')).toBeInTheDocument();
  });
});

/* ---------------- Notificaciones ---------------- */
describe('Notificaciones', () => {
  const N = (over = {}) => ({ id: 1, nivel: 'error', titulo: 'Falló una publicación', mensaje: 'Instagram rechazó el archivo.', creada_en: '2026-11-26T09:00:00-05:00', leida: false, ...over });

  it('lista con nivel en texto, marca una como leída y todas', async () => {
    const calls = stubApi({
      'GET /api/notifications?solo_no_leidas=false&page_size=50': ok({ items: [N(), N({ id: 2, nivel: 'info', titulo: 'Informe listo', leida: true })], total: 2, page: 1, page_size: 50 }),
      'GET /api/settings/notifications': ok({ errores: true, presupuesto: false, resumen_semanal: true }),
      'POST /api/notifications/1/read': ok(N({ leida: true })),
      'POST /api/notifications/read-all': ok({ marcadas: 1 }),
    });
    renderWithProviders(<Notificaciones />);
    const user = userEvent.setup();
    expect(await screen.findByRole('heading', { name: 'Notificaciones' })).toBeInTheDocument();
    expect(await screen.findAllByText(/Falló una publicación/)).not.toHaveLength(0);
    expect(screen.getByText('Error:', { exact: false })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /Marcar como leída/ })).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: /Marcar como leída/ }));
    await waitFor(() => expect(calls.some((c) => c.path === '/api/notifications/1/read')).toBe(true));
    await user.click(screen.getByRole('button', { name: 'Marcar todas como leídas' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/api/notifications/read-all')).toBe(true));
  });

  it('guarda los ajustes con PUT (tres interruptores)', async () => {
    const calls = stubApi({
      'GET /api/notifications?solo_no_leidas=false&page_size=50': ok({ items: [], total: 0, page: 1, page_size: 50 }),
      'GET /api/settings/notifications': ok({ errores: true, presupuesto: false, resumen_semanal: true }),
      'PUT /api/settings/notifications': ok({ errores: true, presupuesto: true, resumen_semanal: true }),
    });
    renderWithProviders(<Notificaciones />);
    const user = userEvent.setup();
    expect(await screen.findByText('Todavía no hay avisos')).toBeInTheDocument();
    const sw = await screen.findByRole('switch', { name: /80 % del presupuesto/ });
    expect(sw).toHaveAttribute('aria-checked', 'false');
    await user.click(sw);
    await user.click(screen.getByRole('button', { name: 'Guardar ajustes' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ errores: true, presupuesto: true, resumen_semanal: true }));
  });

  it('error del servidor: mensaje claro con reintento', async () => {
    stubApi({ 'GET /api/notifications?solo_no_leidas=false&page_size=50': fail(500, 'x', 'No pudimos leer los avisos.') });
    renderWithProviders(<Notificaciones />);
    expect(await screen.findByText('No pudimos leer los avisos.')).toBeInTheDocument();
  });
});

/* ---------------- Respaldos ---------------- */
describe('Respaldos', () => {
  const B = { items: [{ id: 5, creado_en: '2026-11-25T22:00:00-05:00', tamano_bytes: 2048000, valido: null }], total: 1, page: 1, page_size: 50 };

  it('crea un respaldo con frase de paso doble y confirmación', async () => {
    const calls = stubApi({ 'GET /api/backups?page_size=50': ok(B), 'POST /api/backups': ok({ id: 6, creado_en: '2026-11-26T22:00:00-05:00', tamano_bytes: 1, valido: true }, 201) });
    renderWithProviders(<Respaldos />);
    const user = userEvent.setup();
    expect(screen.getByText('Respaldos cifrados')).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: 'Crear respaldo ahora' }));
    const pass = screen.getByLabelText('Frase de paso');
    expect(pass).toHaveAttribute('type', 'password');
    await user.type(pass, 'corto');
    await user.click(screen.getByRole('button', { name: 'Crear respaldo' }));
    expect(await screen.findByText(/al menos 12 caracteres/)).toBeInTheDocument();
    await user.clear(pass);
    await user.type(pass, 'una frase larga y segura');
    await user.type(screen.getByLabelText('Repita la frase de paso'), 'otra distinta');
    await user.click(screen.getByRole('button', { name: 'Crear respaldo' }));
    expect(await screen.findByText(/no coinciden/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Repita la frase de paso'));
    await user.type(screen.getByLabelText('Repita la frase de paso'), 'una frase larga y segura');
    await user.click(screen.getByRole('button', { name: 'Crear respaldo' }));
    expect(await screen.findByText(/confirmar que guardó la frase/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
    await user.click(screen.getByLabelText(/no podré recuperar este respaldo/));
    await user.click(screen.getByRole('button', { name: 'Crear respaldo' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ frase_de_paso: 'una frase larga y segura' }));
  });

  it('comprueba un respaldo y muestra el resultado', async () => {
    const calls = stubApi({
      'GET /api/backups?page_size=50': ok(B),
      'POST /api/backups/5/validate': ok({ id: 5, valido: true, verificacion: 'huella', problemas: [], avisos: ['La cadena de auditoría no se pudo verificar en este equipo.'] }),
    });
    renderWithProviders(<Respaldos />);
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole('button', { name: /Comprobar/ }))[0] as HTMLElement);
    const dlg = await screen.findByRole('dialog');
    await user.click(within(dlg).getByRole('button', { name: 'Comprobar' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/backups/5/validate')?.body).toEqual({}));
    expect(await screen.findByText(/El respaldo está completo/)).toBeInTheDocument();
    expect(screen.getByText(/cadena de auditoría/)).toBeInTheDocument();
  });

  it('restaura solo con frase de paso, la palabra RESTAURAR y el código', async () => {
    const calls = stubApi({
      'GET /api/backups?page_size=50': ok(B),
      'POST /api/confirmation/request': ok({ expira_en_segundos: 300 }),
      'POST /api/backups/5/restore': ok({ restaurado: true, automatizacion: 'pausada', respaldo_previo_id: 9, trabajos_omitidos: 0, avisos: [] }),
    });
    vi.stubGlobal('location', { ...window.location, reload: vi.fn() });
    renderWithProviders(<Respaldos />);
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole('button', { name: /Restaurar/ }))[0] as HTMLElement);
    const dlg = await screen.findByRole('alertdialog');
    await user.click(within(dlg).getByRole('button', { name: 'Pedir código' }));
    await user.type(await within(dlg).findByLabelText('Código de confirmación'), '7788');
    const go = within(dlg).getByRole('button', { name: 'Restaurar respaldo' });
    expect(go).toBeDisabled();
    await user.type(within(dlg).getByLabelText('Frase de paso del respaldo'), 'mi frase');
    await user.type(within(dlg).getByLabelText(/escriba RESTAURAR/), 'restaurar');
    expect(go).toBeDisabled();
    await user.clear(within(dlg).getByLabelText(/escriba RESTAURAR/));
    await user.type(within(dlg).getByLabelText(/escriba RESTAURAR/), 'RESTAURAR');
    await user.click(go);
    await waitFor(() => expect(calls.find((c) => c.path === '/api/backups/5/restore')?.body).toEqual({ confirmacion: 'RESTAURAR', frase_de_paso: 'mi frase', codigo: '7788' }));
  });

  it('estados vacío, no conectado y error', async () => {
    stubApi({ 'GET /api/backups?page_size=50': ok({ items: [], total: 0, page: 1, page_size: 50 }) });
    const a = renderWithProviders(<Respaldos />);
    expect(await screen.findByText('Todavía no hay respaldos')).toBeInTheDocument();
    a.unmount();
    stubApi({});
    const b = renderWithProviders(<Respaldos />);
    expect(await screen.findByText('Los respaldos aún no están conectados')).toBeInTheDocument();
    b.unmount();
    stubApi({ 'GET /api/backups?page_size=50': fail(500, 'x', 'No se pudo leer la carpeta de respaldos.') });
    renderWithProviders(<Respaldos />);
    expect(await screen.findByText('No se pudo leer la carpeta de respaldos.')).toBeInTheDocument();
  });
});

/* ---------------- Privacidad, Redes, Prioridades y cabecera ---------------- */
describe('Política de privacidad (P-29)', () => {
  it('muestra el contenido de la política como texto, con tablas y sin HTML ejecutable', () => {
    renderWithProviders(<Privacidad />);
    expect(screen.getByRole('heading', { level: 1, name: 'Política de privacidad' })).toBeInTheDocument();
    expect(screen.getByText(/Ley 1581 de 2012/, { selector: 'p' })).toBeInTheDocument();
    expect(screen.getAllByRole('table').length).toBeGreaterThan(0);
    expect(screen.getByRole('heading', { name: /Responsable del tratamiento/ })).toBeInTheDocument();
    expect(document.querySelector('script')).toBeNull();
  });
});

describe('Redes sociales', () => {
  it('muestra una tarjeta por red con su estado y SIMULADOR', async () => {
    stubApi({
      'GET /api/system/status': ok({
        servicios: [
          { id: 'facebook', estado: 'funcionando', simulado: true },
          { id: 'instagram', estado: 'sin_configurar', simulado: true, detalle: 'Elija la cuenta en Conexiones.' },
          { id: 'tiktok', estado: 'funcionando', simulado: false },
          { id: 'whatsapp', estado: 'avisos', simulado: false },
        ],
      }),
    });
    renderWithProviders(<Redes />);
    expect(await screen.findByRole('heading', { name: 'Facebook' })).toBeInTheDocument();
    expect(screen.getAllByText('SIMULADOR').length).toBe(2);
    expect(screen.getByText('Elija la cuenta en Conexiones.')).toBeInTheDocument();
    expect(screen.getAllByText(/Asistida/).length).toBe(2);
    expect(screen.getByRole('link', { name: 'Conectar o cambiar cuentas' })).toHaveAttribute('href', '/conexiones');
  });
});

describe('Prioridades y reglas', () => {
  it('muestra las reglas, impide superar los límites duros y guarda con PUT /settings/limites', async () => {
    const calls = stubApi({
      'GET /api/priorities': ok({ items: [{ categoria: 'dotaciones', peso: 40 }], total: 1, page: 1, page_size: 50 }),
      'GET /api/settings': ok({ settings: { limites: { max_contenidos_dia: 4, max_por_red_dia: 3, max_atrasados_al_arrancar: 1 } } }),
      'PUT /api/settings/limites': ok({ clave: 'limites', valor: {} }),
    });
    renderWithProviders(<Prioridades />);
    const user = userEvent.setup();
    expect(await screen.findByRole('heading', { name: 'Prioridades y reglas' })).toBeInTheDocument();
    const field = await screen.findByLabelText('Máximo de publicaciones por día');
    await user.clear(field);
    await user.type(field, '10');
    await user.click(screen.getByRole('button', { name: 'Guardar reglas' }));
    expect(await screen.findByText(/no puede pasar de 8/)).toBeInTheDocument();
    await user.clear(field);
    await user.type(field, '2');
    await user.click(screen.getByRole('button', { name: 'Guardar reglas' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ valor: { max_contenidos_dia: 2, max_por_red_dia: 3, max_atrasados_al_arrancar: 1 } }));
  });
});

describe('Cabecera y pie del panel', () => {
  it('muestra el contador "Por aprobar", el enlace de notificaciones y el pie con la política de privacidad', async () => {
    mockViewport(true);
    stubApi({
      'GET /api/approvals/count': ok({ pendientes: 3 }),
      'GET /api/settings': ok({ modo_real: false }),
      'GET /api/notifications/unread': ok({ count: 2 }),
      'GET /api/automation': ok({ activa: true, motor: 'funcionando', en_cola: 1, vencidas: 0 }),
    });
    renderWithProviders(
      <Routes>
        <Route element={<AppShell />}>
          <Route index element={<p>inicio</p>} />
        </Route>
      </Routes>,
    );
    expect(await screen.findByRole('link', { name: /Por aprobar:\s*3/ })).toHaveAttribute('href', '/aprobaciones');
    expect(await screen.findByRole('link', { name: /Notificaciones: 2 nuevas/ })).toHaveAttribute('href', '/notificaciones');
    const footer = screen.getByRole('contentinfo');
    expect(within(footer).getByRole('link', { name: 'Ver política de privacidad' })).toHaveAttribute('href', '/privacidad');
    expect(screen.getByTestId('simulator-ribbon')).toBeInTheDocument();
  });
});

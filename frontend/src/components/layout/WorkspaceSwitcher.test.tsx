import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Sesion } from '../../api/auth';
import { ok, stubApi } from '../../test/api-stub';
import { renderWithProviders } from '../../test/utils';
import { WorkspaceSwitcher } from './WorkspaceSwitcher';

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
});

function sesion(rol: 'admin' | 'cliente'): Sesion {
  return {
    usuario: { correo: 'redxoria@gmail.com', nombre: 'Dueño', rol },
    emergencia: false,
    cliente_activo: { id: 1, nombre: 'Perchas Colombia', estado: 'activo', operativo: true },
  };
}

describe('Esquina «REDXORIA + empresa»', () => {
  it('muestra REDXORIA y el nombre de la empresa activa', async () => {
    stubApi({ 'GET /api/auth/me': ok(sesion('cliente')) });
    renderWithProviders(<WorkspaceSwitcher />);
    const button = await screen.findByRole('button', { name: 'Espacio de trabajo: Perchas Colombia' });
    expect(button).toHaveTextContent('REDXORIA');
    expect(button).toHaveTextContent('Perchas Colombia');
    expect(button).toHaveAttribute('aria-expanded', 'false');
  });

  // Antes ofrecía «Administración → Panel de negocios»; el panel de un negocio ya no muestra
  // administración de la plataforma: al admin (viendo como) solo le da la vuelta a /admin.
  it('el administrador solo ve «Volver a Administración», sin panel de negocios', async () => {
    const user = userEvent.setup();
    stubApi({ 'GET /api/auth/me': ok(sesion('admin')) });
    renderWithProviders(<WorkspaceSwitcher />);
    await user.click(await screen.findByRole('button', { name: /Espacio de trabajo/ }));
    expect(screen.getByRole('menuitem', { name: 'Volver a Administración' })).toHaveAttribute('href', '/admin');
    expect(screen.queryByRole('menuitem', { name: 'Panel de negocios' })).toBeNull();
    expect(screen.getByRole('menuitem', { name: 'Cerrar sesión' })).toBeInTheDocument();
  });

  it('una persona cliente no ve el panel de negocios', async () => {
    const user = userEvent.setup();
    stubApi({ 'GET /api/auth/me': ok(sesion('cliente')) });
    renderWithProviders(<WorkspaceSwitcher />);
    await user.click(await screen.findByRole('button', { name: /Espacio de trabajo/ }));
    expect(screen.queryByRole('menuitem', { name: 'Panel de negocios' })).toBeNull();
    expect(screen.queryByRole('menuitem', { name: 'Volver a Administración' })).toBeNull();
    expect(screen.queryByText(/Administración/)).toBeNull();
    expect(screen.getByRole('menuitem', { name: 'Cerrar sesión' })).toBeInTheDocument();
  });

  it('Esc cierra el menú y devuelve el foco al botón; el tema se guarda', async () => {
    const user = userEvent.setup();
    stubApi({ 'GET /api/auth/me': ok(sesion('cliente')) });
    renderWithProviders(<WorkspaceSwitcher />);
    const button = await screen.findByRole('button', { name: /Espacio de trabajo/ });
    await user.click(button);
    await user.click(screen.getByRole('menuitemradio', { name: 'Claro' }));
    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
    expect(window.localStorage.getItem('perchas.tema')).toBe('light');
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).toBeNull();
    expect(button).toHaveFocus();
  });
});

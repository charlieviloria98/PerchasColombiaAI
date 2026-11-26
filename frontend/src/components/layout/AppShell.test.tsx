import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { resetCsrfForTests } from '../../api/client';
import { jsonResponse, mockViewport, renderWithProviders } from '../../test/utils';
import { AppShell } from './AppShell';

type Handler = (path: string) => Response;
function stubApi(handler: Handler) {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string) => Promise.resolve(handler(String(input)))),
  );
}

const notFound = () => jsonResponse({ error: { code: 'no_encontrado', message: 'No existe.' } }, 404);

function renderShell() {
  return renderWithProviders(
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<h1>Inicio de prueba</h1>} />
        <Route path="calendario" element={<h1>Calendario de prueba</h1>} />
      </Route>
    </Routes>,
  );
}

beforeEach(() => resetCsrfForTests());
afterEach(() => vi.unstubAllGlobals());

describe('cinta SIMULADOR', () => {
  it('se muestra cuando el backend dice modo_real = false', async () => {
    mockViewport(true);
    stubApi((p) => (p.startsWith('/api/settings') ? jsonResponse({ modo_real: false }) : notFound()));
    renderShell();
    const ribbon = await screen.findByTestId('simulator-ribbon');
    expect(ribbon).toHaveTextContent(/SIMULADOR/);
    expect(within(ribbon).getByRole('link', { name: 'Ver cuáles' })).toHaveAttribute('href', '/redes');
    expect(within(ribbon).queryByRole('button')).toBeNull(); // no se puede cerrar
  });

  it('se muestra si GET /api/settings falla (se asume simulador)', async () => {
    mockViewport(true);
    stubApi(() => notFound());
    renderShell();
    expect(await screen.findByTestId('simulator-ribbon')).toBeInTheDocument();
  });

  it('desaparece cuando modo_real = true', async () => {
    mockViewport(true);
    stubApi((p) => (p.startsWith('/api/settings') ? jsonResponse({ modo_real: true }) : notFound()));
    renderShell();
    await waitFor(() => expect(screen.queryByTestId('simulator-ribbon')).toBeNull());
  });
});

describe('layout responsivo', () => {
  it('en escritorio el menú es fijo (aside) y no hay botón de cajón activo', async () => {
    mockViewport(true);
    stubApi(() => notFound());
    renderShell();
    const aside = await screen.findByRole('complementary', { name: 'Menú lateral' });
    expect(within(aside).getByRole('navigation', { name: 'Principal' })).toBeInTheDocument();
    expect(within(aside).getByRole('link', { name: 'Dashboard' })).toHaveAttribute('aria-current', 'page');
    expect(screen.queryByRole('dialog', { name: 'Menú de navegación' })).toBeNull();
  });

  it('en móvil el menú es un cajón que se abre, atrapa el foco y cierra con Esc', async () => {
    mockViewport(false);
    stubApi(() => notFound());
    const user = userEvent.setup();
    renderShell();

    expect(screen.queryByRole('complementary', { name: 'Menú lateral' })).toBeNull();
    expect(screen.queryByRole('dialog', { name: 'Menú de navegación' })).toBeNull();

    const open = screen.getByRole('button', { name: 'Abrir menú' });
    expect(open).toHaveAttribute('aria-expanded', 'false');
    await user.click(open);

    const drawer = screen.getByRole('dialog', { name: 'Menú de navegación' });
    expect(drawer).toHaveAttribute('aria-modal', 'true');
    expect(within(drawer).getByRole('navigation', { name: 'Principal' })).toBeInTheDocument();
    expect(drawer.contains(document.activeElement)).toBe(true);

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Menú de navegación' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Abrir menú' })).toHaveFocus();
  });

  it('el cajón se cierra al tocar fuera y al navegar', async () => {
    mockViewport(false);
    stubApi(() => notFound());
    const user = userEvent.setup();
    renderShell();

    await user.click(screen.getByRole('button', { name: 'Abrir menú' }));
    await user.click(screen.getByTestId('drawer-scrim'));
    expect(screen.queryByRole('dialog', { name: 'Menú de navegación' })).toBeNull();

    await user.click(screen.getByRole('button', { name: 'Abrir menú' }));
    await user.click(screen.getByRole('link', { name: 'Calendario' }));
    expect(screen.queryByRole('dialog', { name: 'Menú de navegación' })).toBeNull();
    expect(await screen.findByRole('heading', { name: 'Calendario de prueba' })).toBeInTheDocument();
  });

  it('tiene los landmarks header, nav y main y el enlace "Saltar al contenido"', async () => {
    mockViewport(true);
    stubApi(() => notFound());
    renderShell();
    expect(await screen.findByRole('banner')).toBeInTheDocument();
    expect(screen.getByRole('main')).toHaveAttribute('id', 'contenido');
    expect(screen.getByRole('link', { name: 'Saltar al contenido' })).toHaveAttribute('href', '#contenido');
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import { resetCsrfForTests } from '../../api/client';
import { jsonResponse, renderWithProviders } from '../../test/utils';
import { SidebarContent } from './Sidebar';

function stub(pendientes: number | 'sin_servicio') {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string) => {
      if (String(input).startsWith('/api/approvals/count')) {
        return Promise.resolve(
          pendientes === 'sin_servicio'
            ? jsonResponse({ error: { code: 'no_encontrado', message: 'No existe.' } }, 404)
            : jsonResponse({ pendientes }),
        );
      }
      return Promise.resolve(jsonResponse({ error: { code: 'no_encontrado', message: 'No existe.' } }, 404));
    }),
  );
}

beforeEach(() => resetCsrfForTests());
afterEach(() => vi.unstubAllGlobals());

describe('Navegación: contador de "Por aprobar"', () => {
  it('muestra cuántas publicaciones esperan y lo anuncia a lectores de pantalla', async () => {
    stub(3);
    renderWithProviders(<SidebarContent />);
    const link = await screen.findByRole('link', { name: /Por aprobar, 3 pendientes/ });
    expect(link).toHaveAttribute('href', '/aprobaciones');
    expect(screen.getByTestId('approvals-badge')).toHaveTextContent('3');
    expect(screen.getByTestId('approvals-badge')).toHaveAttribute('aria-hidden', 'true');
  });

  it('con una sola dice "1 pendiente"', async () => {
    stub(1);
    renderWithProviders(<SidebarContent />);
    expect(await screen.findByRole('link', { name: /Por aprobar, 1 pendiente$/ })).toBeInTheDocument();
  });

  it('sin pendientes o sin servicio no muestra contador y el enlace sigue ahí', async () => {
    stub(0);
    const { unmount } = renderWithProviders(<SidebarContent />);
    expect(await screen.findByRole('link', { name: 'Por aprobar' })).toBeInTheDocument();
    expect(screen.queryByTestId('approvals-badge')).toBeNull();
    unmount();
    stub('sin_servicio');
    renderWithProviders(<SidebarContent />);
    expect(await screen.findByRole('link', { name: 'Por aprobar' })).toBeInTheDocument();
    expect(screen.queryByTestId('approvals-badge')).toBeNull();
  });
});

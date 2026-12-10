import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import { ok, stubApi } from '../../test/api-stub';
import { renderWithProviders } from '../../test/utils';
import { DashboardAvisos } from './DashboardAvisos';

afterEach(() => vi.unstubAllGlobals());

const GOOGLE_MSG =
  'Se perdió la conexión con Google (el permiso venció o fue retirado). Entre a Conexiones y pulse «Volver a conectar con Google».';

function page(items: unknown[]) {
  return ok({ items, total: items.length, page: 1, page_size: 50 });
}

describe('DashboardAvisos', () => {
  it('muestra el aviso de Google y el de franja vacía con el enlace a Conexiones', async () => {
    const calls = stubApi({
      'GET /api/notifications': page([
        { id: 3, nivel: 'critica', titulo: 'Google requiere reconexión', mensaje: GOOGLE_MSG, creada_en: '2026-12-10T10:00:00-05:00', leida: false, entidad: 'google_reauth' },
        { id: 2, nivel: 'advertencia', titulo: 'Una franja quedó sin publicación', mensaje: 'La franja del 10/12/2026 a las 08:30 quedó sin publicación.', creada_en: '2026-12-10T08:30:00-05:00', leida: false, entidad: 'planificador_franja' },
        { id: 1, nivel: 'info', titulo: 'Informe semanal listo', mensaje: 'x', creada_en: '2026-12-09T08:00:00-05:00', leida: false, entidad: 'informe' },
      ]),
    });
    renderWithProviders(<DashboardAvisos />);
    expect(await screen.findByText(GOOGLE_MSG)).toBeInTheDocument();
    expect(screen.getByText('Una franja quedó sin publicación')).toBeInTheDocument();
    expect(screen.queryByText('Informe semanal listo')).not.toBeInTheDocument();
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    expect(screen.getByRole('link', { name: 'Ir a Conexiones' })).toHaveAttribute('href', '/conexiones');
    expect(calls[0]?.path).toContain('solo_no_leidas=true');
  });

  it('sin avisos pendientes no ocupa espacio en el Dashboard', async () => {
    const calls = stubApi({ 'GET /api/notifications': page([]) });
    renderWithProviders(<DashboardAvisos />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    await new Promise((r) => setTimeout(r, 50)); // deja que la respuesta se pinte
    expect(screen.queryByText('Avisos que requieren atención')).not.toBeInTheDocument();
    expect(screen.queryByRole('listitem')).not.toBeInTheDocument();
  });

  it('solo franjas vacías: no ofrece el enlace a Conexiones', async () => {
    stubApi({
      'GET /api/notifications': page([
        { id: 2, nivel: 'advertencia', titulo: 'Una franja quedó sin publicación', mensaje: 'Motivo más probable: peso 0.', creada_en: '2026-12-10T08:30:00-05:00', leida: false, entidad: 'planificador_franja' },
      ]),
    });
    renderWithProviders(<DashboardAvisos />);
    expect(await screen.findByText('Motivo más probable: peso 0.')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Ir a Conexiones' })).not.toBeInTheDocument();
  });
});

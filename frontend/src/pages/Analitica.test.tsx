import { afterEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { ok, stubApi } from '../test/api-stub';
import { renderWithProviders } from '../test/utils';
import Analitica from './Analitica';

afterEach(() => vi.unstubAllGlobals());

const view = (route: string) =>
  renderWithProviders(
    <Routes>
      <Route path="/analitica/*" element={<Analitica />} />
    </Routes>,
    route,
  );

const METRICS = {
  periodo: { tipo: 'semana', etiqueta: '2026-W47', inicio: '2026-11-16', fin: '2026-11-22' },
  por: 'red',
  grupos: [
    { clave: 'instagram', publicaciones: 4, con_datos: 4, alcance: 1200, interacciones: 90, guardados: 10, comentarios: 5, compartidos: 2, vistas: null, clics: 14, tasa_interaccion: 0.075 },
    { clave: 'tiktok', publicaciones: 1, con_datos: 0, alcance: null, interacciones: null, guardados: null, comentarios: null, compartidos: null, vistas: null, clics: null, tasa_interaccion: null },
  ],
  totales: { alcance: 1200, interacciones: 90, guardados: 10, comentarios: 5, compartidos: 2, vistas: null, clics: 14 },
  anterior: { etiqueta: '2026-W46', totales: {} },
  comparacion: { alcance_pct: 20, interacciones_pct: -5, guardados_pct: null, comentarios_pct: 0 },
  simulado: true,
};

describe('Analítica: métricas', () => {
  it('muestra totales con comparación en texto, marca SIMULADOR y "Sin dato"; los filtros reconsultan', async () => {
    const calls = stubApi({
      'GET /api/analytics/metrics?por=red&periodo=semana&anterior=false': ok(METRICS),
      'GET /api/analytics/metrics?por=franja&periodo=mes&anterior=false': ok({ ...METRICS, por: 'franja', grupos: [{ ...METRICS.grupos[0], clave: 'manana' }] }),
    });
    view('/analitica/metricas');
    expect(await screen.findByText('2026-W47')).toBeInTheDocument();
    expect(screen.getAllByText('SIMULADOR').length).toBeGreaterThan(0);
    expect(screen.getByText('20 % más que el periodo anterior')).toBeInTheDocument();
    expect(screen.getByText('5 % menos que el periodo anterior')).toBeInTheDocument();
    expect(screen.getAllByText('Sin dato').length).toBeGreaterThan(0);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Agrupar'), 'franja');
    await user.selectOptions(screen.getByLabelText('Periodo'), 'mes');
    await waitFor(() => expect(calls.some((c) => c.path === '/api/analytics/metrics?por=franja&periodo=mes&anterior=false')).toBe(true));
  });

  it('sin métricas muestra un estado vacío en español; sin servicio, "aún no está conectada"', async () => {
    stubApi({ 'GET /api/analytics/metrics?por=red&periodo=semana&anterior=false': ok({ ...METRICS, grupos: [] }) });
    const { unmount } = view('/analitica/metricas');
    expect(await screen.findByText('Todavía no hay métricas')).toBeInTheDocument();
    unmount();
    stubApi({});
    view('/analitica/metricas');
    expect(await screen.findByText('Las métricas aún no están conectadas')).toBeInTheDocument();
  });

  it('la navegación por pestañas es accesible y marca la actual', async () => {
    stubApi({});
    view('/analitica');
    const nav = await screen.findByRole('navigation', { name: 'Secciones de analítica' });
    await waitFor(() => expect(within(nav).getByRole('link', { name: 'Métricas' })).toHaveAttribute('aria-current', 'page'));
    expect(within(nav).getAllByRole('link')).toHaveLength(5);
  });
});

describe('Analítica: informes', () => {
  it('lista, ofrece exportar CSV con enlace de descarga y abre el resumen', async () => {
    stubApi({
      'GET /api/reports?tipo=&page_size=50': ok({ items: [], total: 0 }),
      'GET /api/reports?page_size=50': ok({ items: [{ id: 7, tipo: 'semanal', periodo: '2026-W46', creado_en: '2026-11-23T06:10:00-05:00' }], total: 1, page: 1, page_size: 50 }),
      'GET /api/reports/7': ok({ id: 7, tipo: 'semanal', periodo: '2026-W46', creado_en: '2026-11-23T06:10:00-05:00', contenido: { resumen: ['Se publicaron 5 contenidos.'], aviso: 'Correlación, no causalidad.' } }),
    });
    view('/analitica/informes');
    const csv = await screen.findByRole('link', { name: /Exportar CSV/ });
    expect(csv).toHaveAttribute('href', '/api/reports/7/export.csv');
    expect(csv).toHaveAttribute('download');
    await userEvent.setup().click(screen.getByRole('button', { name: /Ver informe/ }));
    expect(await screen.findByText('Se publicaron 5 contenidos.')).toBeInTheDocument();
    expect(screen.getByText('Correlación, no causalidad.')).toBeInTheDocument();
  });

  it('genera un informe con el tipo elegido', async () => {
    const calls = stubApi({
      'GET /api/reports?page_size=50': ok({ items: [], total: 0, page: 1, page_size: 50 }),
      'POST /api/reports/generate': ok({ id: 8, tipo: 'mensual', periodo: '2026-10', creado_en: '2026-11-01T06:10:00-05:00' }),
      'GET /api/reports/8': ok({ id: 8, tipo: 'mensual', periodo: '2026-10', creado_en: '2026-11-01T06:10:00-05:00', contenido: {} }),
    });
    view('/analitica/informes');
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText('Tipo de informe'), 'mensual');
    await user.click(screen.getByRole('button', { name: 'Generar informe' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/reports/generate')?.body).toEqual({ tipo: 'mensual', regenerar: false }));
  });
});

describe('Analítica: recomendaciones y propuestas', () => {
  it('muestra el aviso de correlación, la confianza, los datos de soporte y las limitaciones', async () => {
    const calls = stubApi({
      'GET /api/analytics/recommendations': ok({
        id: 3,
        estado: 'ok',
        mensaje: 'Listo.',
        generado_en: '2026-11-25T08:00:00-05:00',
        periodo: '2026-W47',
        muestra: 20,
        muestra_minima: 10,
        simulado: false,
        aviso: 'Correlación, no causalidad: aviso del programa.',
        recomendaciones: [
          { titulo: 'Publicar videos en la tarde', propuesta: 'Pruebe dos videos por semana a las 5 p. m.', datos_de_soporte: [{ metrica: 'alcance', observacion: 'Videos alcanzan 30 % más' }], confianza: 'media', limitaciones: 'Muestra pequeña.' }],
        descartadas: 1,
      }),
      'POST /api/analytics/recommendations/generate': ok({ estado: 'sin_muestra', mensaje: 'Aún no hay datos suficientes.', muestra: 2, muestra_minima: 10, simulado: false, aviso: 'a', recomendaciones: [], descartadas: 0 }),
    });
    view('/analitica/recomendaciones');
    expect(await screen.findByText(/Correlación no es causalidad/)).toBeInTheDocument();
    expect(await screen.findByText('Publicar videos en la tarde')).toBeInTheDocument();
    expect(screen.getByText('Confianza media')).toBeInTheDocument();
    expect(screen.getByText(/Videos alcanzan 30 % más/)).toBeInTheDocument();
    expect(screen.getByText('Muestra pequeña.')).toBeInTheDocument();
    expect(screen.getByText(/descartaron 1 sugerencias/)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Generar recomendaciones' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.path === '/api/analytics/recommendations/generate')).toBe(true));
  });

  it('sin muestra suficiente lo explica con el mensaje del programa', async () => {
    stubApi({
      'GET /api/analytics/recommendations': ok({ estado: 'sin_muestra', mensaje: 'Aún no hay datos suficientes para recomendar.', muestra: 2, muestra_minima: 10, simulado: false, aviso: 'a', recomendaciones: [], descartadas: 0 }),
    });
    view('/analitica/recomendaciones');
    expect(await screen.findByText('Aún no hay datos suficientes para recomendar.')).toBeInTheDocument();
  });

  const PROPOSAL = {
    id: 11,
    tipo: 'peso',
    objetivo: 'Dotaciones',
    descripcion: 'Subir el peso de Dotaciones.',
    actual: 40,
    propuesto: 55,
    rango: [30, 60],
    estado: 'propuesta',
    motivo: 'Mayor alcance por publicación.',
    soporte: { muestra: 14, alcance_promedio: 900 },
    confianza: 'media',
    creada_en: '2026-11-25T08:00:00-05:00',
    decidida_en: null,
  };

  it('acepta una propuesta tras confirmar', async () => {
    const calls = stubApi({
      'GET /api/analytics/proposals': ok({ items: [PROPOSAL], total: 1, page: 1, page_size: 50 }),
      'POST /api/analytics/proposals/11/accept': ok({ ...PROPOSAL, estado: 'aceptada' }),
    });
    view('/analitica/propuestas');
    const user = userEvent.setup();
    expect(await screen.findByText(/Subir el peso de Dotaciones/)).toBeInTheDocument();
    expect(screen.getByText('Esperando su decisión')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Aceptar/ }));
    const dlg = await screen.findByRole('alertdialog');
    expect(dlg).toHaveTextContent('de 40 a 55');
    await user.click(within(dlg).getByRole('button', { name: 'Aceptar propuesta' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/api/analytics/proposals/11/accept')).toBe(true));
  });

  it('rechaza una propuesta y no ofrece botones si ya fue decidida', async () => {
    const calls = stubApi({
      'GET /api/analytics/proposals': ok({ items: [PROPOSAL, { ...PROPOSAL, id: 12, estado: 'aceptada', decidida_en: '2026-11-26T08:00:00-05:00' }], total: 2, page: 1, page_size: 50 }),
      'POST /api/analytics/proposals/11/reject': ok({ ...PROPOSAL, estado: 'rechazada' }),
    });
    view('/analitica/propuestas');
    const user = userEvent.setup();
    expect(await screen.findAllByRole('button', { name: /Rechazar/ })).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: /Rechazar/ }));
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Rechazar propuesta' }));
    await waitFor(() => expect(calls.some((c) => c.path === '/api/analytics/proposals/11/reject')).toBe(true));
  });
});

describe('Analítica: registro manual', () => {
  it('valida y envía las métricas de TikTok con el id de la publicación', async () => {
    const calls = stubApi({
      'GET /api/posts?red=tiktok&estado=publicado&page_size=100': ok({ items: [{ id: '31', titulo: 'Video de gorras', red: 'tiktok', estado: 'publicado', publicada_en: '2026-11-20T17:30:00-05:00', simulado: false }], total: 1, page: 1, page_size: 100 }),
      'POST /api/analytics/metrics/manual': ok({ guardadas: 2 }),
    });
    view('/analitica/registro-manual');
    const user = userEvent.setup();
    await screen.findByRole('option', { name: /Video de gorras/ });
    await user.click(screen.getByRole('button', { name: 'Guardar métricas' }));
    expect(await screen.findByText(/Elija la publicación/)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Publicación'), '31');
    await user.click(screen.getByRole('button', { name: 'Guardar métricas' }));
    expect(await screen.findByText(/Escriba al menos una cifra/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Alcance/), '12,5');
    await user.click(screen.getByRole('button', { name: 'Guardar métricas' }));
    expect(await screen.findByText(/número entero/)).toBeInTheDocument();
    await user.clear(screen.getByLabelText(/Alcance/));
    await user.type(screen.getByLabelText(/Alcance/), '800');
    await user.type(screen.getByLabelText('Clics'), '25');
    await user.click(screen.getByRole('button', { name: 'Guardar métricas' }));
    await waitFor(() => expect(calls.find((c) => c.path === '/api/analytics/metrics/manual')?.body).toEqual({ publicacion_id: 31, alcance: 800, clics: 25 }));
  });

  it('si no hay publicaciones publicadas lo dice', async () => {
    stubApi({ 'GET /api/posts?red=tiktok&estado=publicado&page_size=100': ok({ items: [], total: 0, page: 1, page_size: 100 }) });
    view('/analitica/registro-manual');
    expect(await screen.findByText(/Todavía no hay publicaciones de esta red/)).toBeInTheDocument();
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { resetCsrfForTests } from '../api/client';
import type { ApprovalItem } from '../api/types';
import { jsonResponse, mockViewport, renderWithProviders } from '../test/utils';
import PorAprobar from './PorAprobar';

const HUELLA_FB = 'a'.repeat(64);
const HUELLA_IG = 'b'.repeat(64);

function item(over: Partial<ApprovalItem> = {}): ApprovalItem {
  return {
    id: 'job-fb',
    post_id: 7,
    red: 'facebook',
    estado: 'pendiente_aprobacion',
    titulo: 'Bordado para mamá',
    texto: 'Bordados personalizados con acabados cuidados.',
    hashtags: ['#Bordados'],
    programada_para: '2027-02-15T17:30:00-05:00',
    simulado: true,
    campana: 'Día de la Madre',
    promocion: null,
    motivo_eleccion: 'Elegida por el planificador. Campaña activa del mes.',
    motivo_pendiente: null,
    huella: HUELLA_FB,
    nombre_archivo: 'bordado.jpg',
    tipo_archivo: 'imagen',
    miniatura_url: '/api/drive/files/drv-1/thumbnail',
    archivo_url: null,
    asistida: false,
    carpeta_asistida: null,
    ...over,
  };
}

const FB = item();
const IG = item({ id: 'job-ig', red: 'instagram', huella: HUELLA_IG, texto: 'Texto para Instagram con acabados cuidados.' });

interface Call {
  method: string;
  path: string;
  body: unknown;
}

/** Simula el backend: lista, CSRF y respuestas configurables para cada mutación. */
function stubApi(opts: {
  items?: ApprovalItem[];
  listStatus?: number;
  mutation?: (call: Call) => Response;
}) {
  const calls: Call[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string, init?: RequestInit) => {
      const path = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined;
      if (path === '/api/csrf') return Promise.resolve(jsonResponse({ csrf_token: 't', header: 'X-CSRF-Token' }));
      if (method === 'GET') {
        if (path.startsWith('/api/approvals/count')) return Promise.resolve(jsonResponse({ pendientes: opts.items?.length ?? 0 }));
        if (opts.listStatus && opts.listStatus !== 200) {
          return Promise.resolve(jsonResponse({ error: { code: 'no_encontrado', message: 'No existe.' } }, opts.listStatus));
        }
        const items = opts.items ?? [];
        return Promise.resolve(jsonResponse({ items, total: items.length, page: 1, page_size: 100 }));
      }
      const call = { method, path, body };
      calls.push(call);
      return Promise.resolve(opts.mutation ? opts.mutation(call) : jsonResponse({}));
    }),
  );
  return calls;
}

beforeEach(() => {
  resetCsrfForTests();
  mockViewport(true);
});
afterEach(() => vi.unstubAllGlobals());

describe('Por aprobar: estados', () => {
  it('muestra el estado de carga mientras llega la lista', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => undefined)));
    renderWithProviders(<PorAprobar />);
    expect(screen.getByRole('heading', { name: 'Por aprobar', level: 1 })).toBeInTheDocument();
    expect(screen.getByText(/Cargando/)).toBeInTheDocument();
  });

  it('estado vacío con explicación y sin inventar datos', async () => {
    stubApi({ items: [] });
    renderWithProviders(<PorAprobar />);
    expect(await screen.findByText('No hay nada por aprobar')).toBeInTheDocument();
    expect(screen.getByText(/aparecerá aquí para que la revise/)).toBeInTheDocument();
  });

  it('si el servicio aún no existe (404) lo dice en lugar de inventar', async () => {
    stubApi({ listStatus: 404 });
    renderWithProviders(<PorAprobar />);
    expect(await screen.findByText('La aprobación de publicaciones aún no está conectada')).toBeInTheDocument();
  });

  it('un error del servidor se explica y ofrece reintentar', async () => {
    stubApi({ listStatus: 500 });
    renderWithProviders(<PorAprobar />);
    expect(await screen.findByText('No pudimos cargar esta información')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Intentar de nuevo' })).toBeInTheDocument();
  });
});

describe('Por aprobar: tarjeta por publicación', () => {
  it('agrupa las redes de una publicación en pestañas con vista previa, texto, hora y simulador', async () => {
    stubApi({ items: [FB, IG] });
    renderWithProviders(<PorAprobar />);
    const card = await screen.findByRole('article', { name: 'Bordado para mamá' });
    expect(screen.getByText('Hay 2 publicaciones esperando su aprobación.')).toBeInTheDocument();
    const tabs = within(card).getAllByRole('tab');
    expect(tabs.map((t) => t.textContent)).toEqual(['Facebook', 'Instagram']);
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true');
    // la vista previa es del mismo origen y tiene texto alternativo
    const img = within(card).getByRole('img', { name: /Vista previa de bordado\.jpg para Facebook/ });
    expect(img).toHaveAttribute('src', '/api/drive/files/drv-1/thumbnail');
    expect(within(card).getByText('Bordados personalizados con acabados cuidados.')).toBeInTheDocument();
    expect(within(card).getAllByText('#Bordados').length).toBeGreaterThan(0);
    expect(within(card).getAllByText(/Día de la Madre/).length).toBeGreaterThan(0);
    expect(within(card).getByText('SIMULADOR')).toBeInTheDocument();
    expect(within(card).getByText('Por aprobar')).toBeInTheDocument();
    expect(within(card).getAllByText('Por qué se eligió este contenido').length).toBeGreaterThan(0);
  });

  it('las pestañas se mueven con las flechas del teclado', async () => {
    stubApi({ items: [FB, IG] });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    const fb = await screen.findByRole('tab', { name: 'Facebook' });
    fb.focus();
    await user.keyboard('{ArrowRight}');
    const ig = screen.getByRole('tab', { name: 'Instagram' });
    expect(ig).toHaveFocus();
    expect(ig).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText('Texto para Instagram con acabados cuidados.')).toBeVisible();
    await user.keyboard('{ArrowLeft}');
    expect(screen.getByRole('tab', { name: 'Facebook' })).toHaveFocus();
  });

  it('un video preparado se muestra con controles; WhatsApp y TikTok explican que son asistidos', async () => {
    stubApi({
      items: [
        item({
          id: 'job-tt',
          red: 'tiktok',
          tipo_archivo: 'video',
          archivo_url: '/api/approvals/job-tt/archivo',
          asistida: true,
          carpeta_asistida: 'Para TikTok',
        }),
      ],
    });
    renderWithProviders(<PorAprobar />);
    await screen.findByRole('article');
    const video = document.querySelector('video');
    expect(video).toHaveAttribute('src', '/api/approvals/job-tt/archivo');
    expect(video).toHaveAttribute('controls');
    expect(video).toHaveAttribute('aria-label', expect.stringContaining('TikTok asistido'));
    expect(screen.getByText(/carpeta «Para TikTok» de Drive/)).toBeInTheDocument();
  });

  it('avisa cuando una publicación vuelve a pedir aprobación por un cambio', async () => {
    stubApi({ items: [item({ motivo_pendiente: 'Cambió el texto después de aprobar.' })] });
    renderWithProviders(<PorAprobar />);
    expect(await screen.findByText(/Necesita su aprobación de nuevo: Cambió el texto/)).toBeInTheDocument();
  });
});

describe('Por aprobar: acciones', () => {
  it('Aprobar envía la huella de lo que se ve y avisa', async () => {
    const calls = stubApi({
      items: [FB],
      mutation: () => jsonResponse({ id: 'job-fb', estado: 'programado', huella: HUELLA_FB, paquete: null }),
    });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Aprobar' }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]).toEqual({ method: 'POST', path: '/api/approvals/job-fb/approve', body: { huella: HUELLA_FB } });
    expect(await screen.findByText('Aprobada para Facebook')).toBeInTheDocument();
  });

  it('si el contenido cambió (409) lo explica con palabras simples', async () => {
    stubApi({
      items: [FB],
      mutation: () => jsonResponse({ error: { code: 'contenido_cambio', message: 'El contenido cambió.' } }, 409),
    });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Aprobar' }));
    expect(await screen.findByText(/El contenido cambió mientras lo revisaba/)).toBeInTheDocument();
  });

  it('una red asistida avisa dónde quedó el paquete', async () => {
    stubApi({
      items: [item({ id: 'job-wa', red: 'whatsapp', asistida: true, carpeta_asistida: 'Para WhatsApp' })],
      mutation: () =>
        jsonResponse({
          id: 'job-wa',
          estado: 'programado',
          huella: HUELLA_FB,
          paquete: { carpeta: 'Para WhatsApp', entregado: false, detalle: 'La carpeta «Para WhatsApp» de Drive aún no está conectada.' },
        }),
    });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Aprobar' }));
    expect(await screen.findByText('El paquete no quedó en Drive')).toBeInTheDocument();
    expect(screen.getByText(/aún no está conectada/)).toBeInTheDocument();
  });

  it('Aprobar las N redes usa el lote con la huella de cada una', async () => {
    const calls = stubApi({
      items: [FB, IG],
      mutation: () =>
        jsonResponse({
          resultados: [
            { id: 'job-fb', aprobada: true, estado: 'programado' },
            { id: 'job-ig', aprobada: true, estado: 'programado' },
          ],
          aprobadas: 2,
        }),
    });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Aprobar las 2 redes' }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]?.path).toBe('/api/approvals/approve-batch');
    expect(calls[0]?.body).toEqual({
      items: [
        { id: 'job-fb', huella: HUELLA_FB },
        { id: 'job-ig', huella: HUELLA_IG },
      ],
    });
    expect(await screen.findByText('Aprobó 2 redes')).toBeInTheDocument();
  });

  it('Rechazar pide confirmación, deja escribir un motivo y lo envía', async () => {
    const calls = stubApi({ items: [FB], mutation: () => jsonResponse({ id: 'job-fb', estado: 'omitido' }) });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Rechazar' }));
    const dialog = await screen.findByRole('alertdialog', { name: '¿Rechazar la publicación en Facebook?' });
    expect(calls).toHaveLength(0); // nada se envía sin confirmar
    await user.type(within(dialog).getByLabelText('Motivo (opcional)'), 'No va con la campaña');
    await user.click(within(dialog).getByRole('button', { name: 'Rechazar' }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]).toEqual({ method: 'POST', path: '/api/approvals/job-fb/reject', body: { motivo: 'No va con la campaña' } });
    expect(await screen.findByText('Rechazada para Facebook')).toBeInTheDocument();
  });

  it('Cancelar en el diálogo de rechazo no envía nada (Esc también cierra)', async () => {
    const calls = stubApi({ items: [FB] });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Rechazar' }));
    await screen.findByRole('alertdialog');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(calls).toHaveLength(0);
  });
});

describe('Por aprobar: editar el texto', () => {
  it('guarda el texto nuevo y no deja aprobar mientras se edita', async () => {
    const calls = stubApi({
      items: [FB],
      mutation: () => jsonResponse({ item: { ...FB, texto: 'Texto nuevo' }, mensaje: 'Guardamos el texto. Recuerde aprobar la publicación para que salga.' }),
    });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Editar texto' }));
    const box = screen.getByLabelText('Texto para Facebook');
    expect(screen.getByRole('button', { name: 'Aprobar' })).toBeDisabled();
    await user.clear(box);
    await user.type(box, 'Uniformes bordados para tu empresa');
    await user.click(screen.getByRole('button', { name: 'Guardar texto' }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]).toEqual({
      method: 'PUT',
      path: '/api/approvals/job-fb/text',
      body: { texto: 'Uniformes bordados para tu empresa' },
    });
    expect(await screen.findByText('Texto guardado para Facebook')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByLabelText('Texto para Facebook')).toBeNull());
  });

  it('si el validador rechaza el texto muestra las razones legibles y deja corregir', async () => {
    stubApi({
      items: [FB],
      mutation: () =>
        jsonResponse(
          {
            error: {
              code: 'texto_rechazado',
              message: 'El texto no pasó la revisión de contenido para Facebook: Afirmación sin respaldo «gratis». No se guardó; corríjalo e inténtelo de nuevo.',
            },
          },
          422,
        ),
    });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Editar texto' }));
    const box = screen.getByLabelText('Texto para Facebook');
    await user.clear(box);
    await user.type(box, 'Bordados gratis para todos');
    await user.click(screen.getByRole('button', { name: 'Guardar texto' }));
    expect(await screen.findByText(/no pasó la revisión de contenido para Facebook/)).toBeInTheDocument();
    expect(screen.getByLabelText('Texto para Facebook')).toHaveAttribute('aria-invalid', 'true'); // sigue editable
    expect(screen.getByLabelText('Texto para Facebook')).toHaveValue('Bordados gratis para todos');
  });

  it('un texto vacío se corrige en pantalla sin llamar al servidor', async () => {
    const calls = stubApi({ items: [FB] });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Editar texto' }));
    await user.clear(screen.getByLabelText('Texto para Facebook'));
    await user.click(screen.getByRole('button', { name: 'Guardar texto' }));
    expect(await screen.findByText('Escriba el texto de la publicación.')).toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });

  it('Cancelar la edición vuelve a mostrar el texto original', async () => {
    stubApi({ items: [FB] });
    const user = userEvent.setup();
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Editar texto' }));
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByLabelText('Texto para Facebook')).toBeNull();
    expect(screen.getByText('Bordados personalizados con acabados cuidados.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Aprobar' })).toBeEnabled();
  });
});

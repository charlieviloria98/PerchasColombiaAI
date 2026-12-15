import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { resetCsrfForTests } from '../api/client';
import type { Song } from '../api/music';
import type { ApprovalItem } from '../api/types';
import { jsonResponse, mockViewport, renderWithProviders } from '../test/utils';
import PorAprobar from './PorAprobar';

const SONG_A: Song = {
  id: 'a'.repeat(64),
  nombre: 'Cumbia alegre',
  formato: 'mp3',
  duracion_s: 125,
  bytes: 3_000_000,
  subida_en: '2027-02-15T10:00:00-05:00',
  audio_url: `/api/musica/${'a'.repeat(64)}/audio`,
};
const SONG_B: Song = { ...SONG_A, id: 'b'.repeat(64), nombre: 'Vallenato suave', audio_url: `/api/musica/${'b'.repeat(64)}/audio` };

function video(over: Partial<ApprovalItem> = {}): ApprovalItem {
  return {
    id: 'job-fb',
    post_id: 7,
    red: 'facebook',
    estado: 'pendiente_aprobacion',
    titulo: 'Video del taller',
    texto: 'Así bordamos tu logo.',
    hashtags: [],
    programada_para: '2027-02-15T17:30:00-05:00',
    simulado: true,
    huella: 'c'.repeat(64),
    nombre_archivo: 'taller.mp4',
    tipo_archivo: 'video',
    archivo_url: '/api/approvals/job-fb/archivo',
    asistida: false,
    musica_disponible: true,
    musica: null,
    ...over,
  };
}

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function stubApi(opts: { items: ApprovalItem[]; songs?: Song[]; music?: (call: Call) => Response }) {
  const calls: Call[] = [];
  let songs = [...(opts.songs ?? [])];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string, init?: RequestInit) => {
      const path = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : init?.body;
      if (path === '/api/csrf') return Promise.resolve(jsonResponse({ csrf_token: 't', header: 'X-CSRF-Token' }));
      if (method === 'GET' && path.startsWith('/api/musica')) {
        return Promise.resolve(jsonResponse({ items: songs, max_bytes: 30 * 1024 * 1024, max_canciones: 200 }));
      }
      if (method === 'GET') {
        if (path.startsWith('/api/approvals/count')) return Promise.resolve(jsonResponse({ pendientes: opts.items.length }));
        return Promise.resolve(jsonResponse({ items: opts.items, total: opts.items.length, page: 1, page_size: 100 }));
      }
      const call = { method, path, body };
      calls.push(call);
      if (method === 'POST' && path === '/api/musica') {
        songs = [...songs, SONG_B];
        return Promise.resolve(jsonResponse(SONG_B, 201));
      }
      if (method === 'DELETE' && path.startsWith('/api/musica/')) {
        songs = songs.filter((s) => !path.endsWith(s.id));
        return Promise.resolve(new Response(null, { status: 204 }));
      }
      if (opts.music) return Promise.resolve(opts.music(call));
      const id = path.split('/')[3] ?? '';
      const target = opts.items.find((i) => i.id === id) ?? opts.items[0];
      return Promise.resolve(jsonResponse({ item: target, mensaje: 'Pusimos «Cumbia alegre» de fondo.' }));
    }),
  );
  return calls;
}

beforeEach(() => {
  resetCsrfForTests();
  mockViewport(true);
});

describe('Por aprobar: música de fondo', () => {
  it('un video ofrece elegir música; una imagen no', async () => {
    stubApi({
      items: [video(), video({ id: 'job-img', post_id: 8, tipo_archivo: 'imagen', musica_disponible: false, titulo: 'Foto' })],
    });
    renderWithProviders(<PorAprobar />);
    const cards = await screen.findAllByRole('article');
    expect(within(cards[0] as HTMLElement).getByRole('button', { name: 'Elegir música de fondo' })).toBeInTheDocument();
    expect(within(cards[0] as HTMLElement).getByText('Sin música: el video suena como se grabó.')).toBeInTheDocument();
    expect(within(cards[1] as HTMLElement).queryByRole('button', { name: /música/i })).not.toBeInTheDocument();
  });

  it('elige una canción, la pone en todas las redes del video y avisa que hay que aprobar de nuevo', async () => {
    const user = userEvent.setup();
    const calls = stubApi({
      items: [video(), video({ id: 'job-ig', red: 'instagram', huella: 'd'.repeat(64) })],
      songs: [SONG_A],
    });
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Elegir música de fondo' }));
    const dialog = await screen.findByRole('dialog', { name: 'Música de fondo' });
    expect(within(dialog).getByText(/derecho a usar en publicidad/)).toBeInTheDocument();
    const put = within(dialog).getByRole('button', { name: 'Poner esta música' });
    expect(put).toBeDisabled();
    await user.click(within(dialog).getByRole('radio', { name: /Cumbia alegre/ }));
    expect(within(dialog).getByText(/2:05 · MP3/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Escuchar Cumbia alegre')).toHaveAttribute('src', SONG_A.audio_url);
    expect(within(dialog).getByRole('checkbox', { name: /Usar la misma música en Instagram/ })).toBeChecked();
    await user.click(within(dialog).getByRole('checkbox', { name: /Conservar el sonido original/ }));
    await user.click(put);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    const puts = calls.filter((c) => c.method === 'PUT');
    expect(puts.map((c) => c.path)).toEqual(['/api/approvals/job-fb/musica', '/api/approvals/job-ig/musica']);
    expect(puts[0]?.body).toEqual({ cancion_id: SONG_A.id, volumen: 60, conservar_audio: false });
    expect(await screen.findByText(/Pusimos «Cumbia alegre» de fondo/)).toBeInTheDocument();
  });

  it('sube una canción nueva y la deja elegida', async () => {
    const user = userEvent.setup();
    const calls = stubApi({ items: [video()] });
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Elegir música de fondo' }));
    const dialog = await screen.findByRole('dialog', { name: 'Música de fondo' });
    expect(within(dialog).getByText(/Todavía no tiene canciones/)).toBeInTheDocument();
    const input = dialog.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, new File(['ID3'], 'Vallenato suave.mp3', { type: 'audio/mpeg' }));
    expect(await within(dialog).findByRole('radio', { name: /Vallenato suave/ })).toBeChecked();
    const upload = calls.find((c) => c.method === 'POST');
    expect(upload?.path).toBe('/api/musica');
    expect(upload?.body).toBeInstanceOf(FormData);
  });

  it('muestra la música puesta y permite quitarla', async () => {
    const user = userEvent.setup();
    const calls = stubApi({
      items: [video({ musica: { cancion_id: SONG_A.id, nombre: 'Cumbia alegre', volumen: 40, conservar_audio: true } })],
      songs: [SONG_A],
    });
    renderWithProviders(<PorAprobar />);
    expect(await screen.findByText('«Cumbia alegre» al 40 %, con el sonido original debajo.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Cambiar o quitar la música' }));
    const dialog = await screen.findByRole('dialog', { name: 'Música de fondo' });
    expect(within(dialog).getByRole('radio', { name: /Cumbia alegre/ })).toBeChecked();
    expect(within(dialog).getByLabelText(/Volumen de la canción: 40 %/)).toHaveValue('40');
    await user.click(within(dialog).getByRole('button', { name: 'Quitar música' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ cancion_id: null, volumen: 40, conservar_audio: true });
  });

  it('si el servidor rechaza la música, el mensaje queda en la ventana', async () => {
    const user = userEvent.setup();
    stubApi({
      items: [video()],
      songs: [SONG_A],
      music: () =>
        jsonResponse({ error: { code: 'musica_fallo', message: 'No se pudo poner la música: FFmpeg falló.' } }, 422),
    });
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Elegir música de fondo' }));
    const dialog = await screen.findByRole('dialog', { name: 'Música de fondo' });
    await user.click(within(dialog).getByRole('radio', { name: /Cumbia alegre/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Poner esta música' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Facebook: No se pudo poner la música: FFmpeg falló.');
  });

  it('si falla una sola red lo dice, y al reintentar no repite la que ya quedó', async () => {
    const user = userEvent.setup();
    const items = [video(), video({ id: 'job-ig', red: 'instagram', huella: 'd'.repeat(64) })];
    let igFails = true;
    const calls = stubApi({
      items,
      songs: [SONG_A],
      music: (call) => {
        if (call.path.includes('job-ig') && igFails) {
          igFails = false;
          return jsonResponse({ error: { code: 'musica_ocupada', message: 'Ya se está poniendo música.' } }, 409);
        }
        return jsonResponse({ item: items[0], mensaje: 'Pusimos «Cumbia alegre» de fondo.' });
      },
    });
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Elegir música de fondo' }));
    const dialog = await screen.findByRole('dialog', { name: 'Música de fondo' });
    await user.click(within(dialog).getByRole('radio', { name: /Cumbia alegre/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Poner esta música' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Instagram: Ya se está poniendo música.');
    expect(screen.getByText('Se cambió en 1 de 2 redes')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Poner esta música' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(calls.filter((c) => c.method === 'PUT').map((c) => c.path)).toEqual([
      '/api/approvals/job-fb/musica',
      '/api/approvals/job-ig/musica',
      '/api/approvals/job-ig/musica',
    ]);
  });

  it('quitar una canción de la biblioteca', async () => {
    const user = userEvent.setup();
    const calls = stubApi({ items: [video()], songs: [SONG_A] });
    renderWithProviders(<PorAprobar />);
    await user.click(await screen.findByRole('button', { name: 'Elegir música de fondo' }));
    const dialog = await screen.findByRole('dialog', { name: 'Música de fondo' });
    await user.click(within(dialog).getByRole('button', { name: 'Quitar «Cumbia alegre» de la biblioteca' }));
    expect(await within(dialog).findByText(/Todavía no tiene canciones/)).toBeInTheDocument();
    expect(calls.find((c) => c.method === 'DELETE')?.path).toBe(`/api/musica/${SONG_A.id}`);
  });
});

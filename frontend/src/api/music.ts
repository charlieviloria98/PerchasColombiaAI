/** Música de fondo: biblioteca de canciones (/api/musica) y canción de cada video por aprobar. */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from './client';
import { useResource } from './hooks';
import { APPROVALS_ENDPOINT } from './approvals';
import type { ApprovalItem } from './types';

export const MUSIC_ENDPOINT = '/api/musica';

export interface Song {
  id: string;
  nombre: string;
  formato: 'mp3' | 'm4a';
  duracion_s: number;
  bytes: number;
  subida_en: string;
  audio_url: string;
}

export interface SongList {
  items: Song[];
  max_bytes: number;
  max_canciones: number;
}

export interface MusicChoice {
  /** `null` quita la música. */
  cancion_id: string | null;
  volumen: number;
  conservar_audio: boolean;
}

/** Canciones de la biblioteca (solo se pide cuando el diálogo está abierto). */
export function useSongs(enabled: boolean) {
  return useResource<SongList>('music-songs', MUSIC_ENDPOINT, undefined, { enabled });
}

export function useUploadSong() {
  const qc = useQueryClient();
  return useMutation<Song, Error, File>({
    mutationFn: (file) => {
      const form = new FormData();
      form.append('archivo', file);
      return api.upload<Song>(MUSIC_ENDPOINT, form);
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: ['music-songs'] }),
  });
}

export function useDeleteSong() {
  const qc = useQueryClient();
  return useMutation<void, Error, string>({
    mutationFn: (id) => api.delete<void>(`${MUSIC_ENDPOINT}/${encodeURIComponent(id)}`),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['music-songs'] }),
  });
}

/**
 * Pone, cambia o quita la música de varias redes de una publicación, UNA POR UNA (cada red tiene su
 * propia copia del video). Devuelve el resultado de cada red; un fallo no detiene a las demás.
 */
export function useSetApprovalMusic() {
  const qc = useQueryClient();
  return useMutation<
    { id: string; ok: boolean; mensaje: string; item?: ApprovalItem }[],
    Error,
    { ids: string[]; choice: MusicChoice }
  >({
    mutationFn: async ({ ids, choice }) => {
      const results: { id: string; ok: boolean; mensaje: string; item?: ApprovalItem }[] = [];
      for (const id of ids) {
        try {
          const res = await api.put<{ item: ApprovalItem; mensaje: string }>(
            `${APPROVALS_ENDPOINT}/${encodeURIComponent(id)}/musica`,
            choice,
          );
          results.push({ id, ok: true, mensaje: res.mensaje, item: res.item });
        } catch (err) {
          results.push({ id, ok: false, mensaje: userMessage(err) });
        }
      }
      return results;
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['approvals'] });
      void qc.invalidateQueries({ queryKey: ['approvals-count'] });
      void qc.invalidateQueries({ queryKey: ['automation'] });
    },
  });
}

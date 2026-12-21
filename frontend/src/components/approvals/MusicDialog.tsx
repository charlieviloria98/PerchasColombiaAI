import { useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Music, Trash2, Upload } from 'lucide-react';
import { userMessage } from '../../api/client';
import { useDeleteSong, useSetApprovalMusic, useSongs, useUploadSong } from '../../api/music';
import type { Song } from '../../api/music';
import type { ApprovalItem } from '../../api/types';
import { AVISO_MUSICA } from '../../legal/avisos';
import { cn, formatBytes } from '../../lib/format';
import { useFocusTrap } from '../../lib/hooks';
import { Button } from '../ui/Button';
import { useToast } from '../ui/Toast';

const DEFAULT_VOLUME = 60;

export function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

interface MusicDialogProps {
  /** Red desde la que se abrió. */
  item: ApprovalItem;
  /** Las demás redes de la misma publicación que también aceptan música. */
  others: ApprovalItem[];
  networkName: (item: ApprovalItem) => string;
  onClose: () => void;
}

/**
 * Elegir la canción de fondo del video. La biblioteca es del cliente: se suben canciones MP3 o M4A
 * y se escuchan aquí. Poner, cambiar o quitar la música NUNCA aprueba: hay que aprobar de nuevo.
 */
export function MusicDialog({ item, others, networkName, onClose }: MusicDialogProps) {
  const toast = useToast();
  const ref = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const titleId = useId();
  const descId = useId();
  const volumeId = useId();
  const listLabel = useId();
  const songs = useSongs(true);
  const upload = useUploadSong();
  const remove = useDeleteSong();
  const apply = useSetApprovalMusic();
  const [selected, setSelected] = useState<string | null>(item.musica?.cancion_id ?? null);
  const [volume, setVolume] = useState(item.musica?.volumen ?? DEFAULT_VOLUME);
  const [keepOriginal, setKeepOriginal] = useState(item.musica?.conservar_audio ?? true);
  const [allNetworks, setAllNetworks] = useState(others.length > 0);
  const [uploadError, setUploadError] = useState<string>();
  const [applyError, setApplyError] = useState<string>();
  const [removing, setRemoving] = useState(false);
  /** Redes que ya quedaron bien con esa misma elección: al reintentar no se repiten. */
  const doneRef = useRef<{ choice: string; ids: Set<string> }>({ choice: '', ids: new Set() });
  const busy = apply.isPending;
  const locked = busy || upload.isPending;

  useFocusTrap(ref, true, locked ? undefined : onClose, '[data-initial-focus]');

  const list = songs.data?.items ?? [];

  const targets = allNetworks ? [item, ...others] : [item];

  const onFile = (file: File | undefined) => {
    if (!file) return;
    setUploadError(undefined);
    const max = songs.data?.max_bytes;
    if (max && file.size > max) {
      setUploadError(`La canción pesa ${formatBytes(file.size)}; el máximo es ${formatBytes(max)}.`);
      if (fileRef.current) fileRef.current.value = '';
      return;
    }
    upload.mutate(file, {
      onSuccess: (song) => {
        setSelected(song.id);
        toast.push({ tone: 'exito', title: 'Canción agregada', message: `«${song.nombre}» quedó en su biblioteca.` });
      },
      onError: (err) => setUploadError(userMessage(err)),
      onSettled: () => {
        if (fileRef.current) fileRef.current.value = '';
      },
    });
  };

  const onDelete = (song: Song) => {
    remove.mutate(song.id, {
      onSuccess: () => {
        if (selected === song.id) setSelected(null);
        toast.push({
          tone: 'info',
          title: 'Canción quitada de la biblioteca',
          message: 'Los videos donde ya la puso no cambian.',
        });
      },
      onError: (err) => toast.push({ tone: 'error', title: 'No se pudo quitar la canción', message: userMessage(err) }),
    });
  };

  const run = (cancion: string | null) => {
    setApplyError(undefined);
    setRemoving(cancion === null);
    const choice = { cancion_id: cancion, volumen: volume, conservar_audio: keepOriginal };
    const choiceKey = JSON.stringify(choice);
    if (doneRef.current.choice !== choiceKey) doneRef.current = { choice: choiceKey, ids: new Set() };
    const ids = targets.map((t) => t.id).filter((id) => !doneRef.current.ids.has(id));
    if (ids.length === 0) {
      onClose();
      return;
    }
    apply.mutate(
      { ids, choice },
      {
        onSuccess: (results) => {
          const failed = results.filter((r) => !r.ok);
          const done = results.filter((r) => r.ok);
          done.forEach((r) => doneRef.current.ids.add(r.id));
          if (failed.length === 0) {
            toast.push({
              tone: 'exito',
              title: cancion ? 'Música puesta' : 'Música quitada',
              message: done[0]?.mensaje ?? '',
            });
            onClose();
            return;
          }
          const byId = new Map(targets.map((t) => [t.id, networkName(t)]));
          setApplyError(failed.map((f) => `${byId.get(f.id) ?? 'Red'}: ${f.mensaje}`).join(' '));
          if (done.length > 0) {
            toast.push({
              tone: 'aviso',
              title: `Se cambió en ${done.length} de ${results.length} redes`,
              message: 'Revise el mensaje en la ventana de música.',
            });
          }
        },
        onError: (err) => setApplyError(userMessage(err)),
      },
    );
  };

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-[var(--scrim)]" aria-hidden="true" onClick={locked ? undefined : onClose} />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        tabIndex={-1}
        className="fade-in relative max-h-[calc(100dvh-2rem)] w-full max-w-lg overflow-y-auto overscroll-contain rounded-2xl border border-line bg-surface p-6 shadow-modal sm:p-7"
      >
        <div className="flex items-start gap-3">
          <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary-soft">
            <Music size={20} aria-hidden="true" className="text-brand-fg" />
          </span>
          <div className="min-w-0">
            <h2 id={titleId} className="text-h2 font-semibold text-ink">
              Música de fondo
            </h2>
            <p id={descId} className="mt-1 text-base text-ink-2">
              Elija la canción que sonará en el video de {networkName(item)}. Después revise el video y apruébelo de nuevo.
            </p>
          </div>
        </div>

        <p className="mt-4 rounded-md bg-sem-info-bg px-3 py-2 text-small text-sem-info-fg">{AVISO_MUSICA}</p>

        <section className="mt-5 space-y-2" aria-labelledby={listLabel}>
          <h3 id={listLabel} className="text-small font-semibold text-ink-2">
            Sus canciones
          </h3>
          {songs.isLoading ? (
            <p className="text-small text-ink-2">Cargando canciones...</p>
          ) : songs.isError ? (
            <p role="alert" className="text-small font-semibold text-sem-error-fg">
              {userMessage(songs.error)}
            </p>
          ) : list.length === 0 ? (
            <p className="rounded-md border border-dashed border-line-strong px-3 py-4 text-center text-small text-ink-2">
              Todavía no tiene canciones. Suba un MP3 o M4A para empezar.
            </p>
          ) : (
            <div role="radiogroup" aria-labelledby={listLabel} className="max-h-72 space-y-2 overflow-y-auto pr-1">
              {list.map((song) => {
                const checked = selected === song.id;
                return (
                  <div
                    key={song.id}
                    className={cn(
                      'rounded-lg border p-3 transition-[border-color,background-color] duration-fast',
                      checked ? 'border-primary bg-primary-soft' : 'border-line bg-surface',
                    )}
                  >
                    <div className="flex items-start gap-3">
                      <input
                        type="radio"
                        name={`${titleId}-cancion`}
                        id={`${titleId}-${song.id}`}
                        checked={checked}
                        onChange={() => setSelected(song.id)}
                        className="mt-1 h-5 w-5 shrink-0 accent-[var(--color-primary)]"
                      />
                      <label htmlFor={`${titleId}-${song.id}`} className="min-w-0 flex-1 cursor-pointer">
                        <span className="block break-words font-semibold text-ink">{song.nombre}</span>
                        <span className="block text-small text-ink-2">
                          {formatDuration(song.duracion_s)} · {song.formato.toUpperCase()}
                        </span>
                      </label>
                      <Button
                        variant="tertiary"
                        className="min-h-touch shrink-0 px-2"
                        aria-label={`Quitar «${song.nombre}» de la biblioteca`}
                        icon={<Trash2 size={16} aria-hidden="true" />}
                        onClick={() => onDelete(song)}
                        disabled={busy || remove.isPending}
                      />
                    </div>
                    <audio
                      src={song.audio_url}
                      controls
                      preload="none"
                      aria-label={`Escuchar ${song.nombre}`}
                      className="mt-2 w-full"
                    />
                  </div>
                );
              })}
            </div>
          )}
          <div>
            <input
              ref={fileRef}
              type="file"
              accept=".mp3,.m4a,audio/mpeg,audio/mp4,audio/x-m4a"
              className="sr-only"
              tabIndex={-1}
              aria-hidden="true"
              onChange={(e) => onFile(e.target.files?.[0])}
            />
            <Button
              variant="secondary"
              icon={<Upload size={16} aria-hidden="true" />}
              onClick={() => fileRef.current?.click()}
              loading={upload.isPending}
              loadingLabel="Subiendo canción..."
              disabled={busy}
            >
              Subir canción (MP3 o M4A)
            </Button>
            {uploadError ? (
              <p role="alert" className="mt-1 text-small font-semibold text-sem-error-fg">
                {uploadError}
              </p>
            ) : null}
          </div>
        </section>

        <div className="mt-5 space-y-4">
          <div>
            <label htmlFor={volumeId} className="block text-small font-semibold text-ink-2">
              Volumen de la canción: {volume} %
            </label>
            <input
              id={volumeId}
              type="range"
              min={5}
              max={100}
              step={5}
              value={volume}
              onChange={(e) => setVolume(Number(e.target.value))}
              className="mt-1 w-full accent-[var(--color-primary)]"
            />
          </div>
          <label className="flex min-h-touch items-center gap-3 text-base text-ink">
            <input
              type="checkbox"
              checked={keepOriginal}
              onChange={(e) => setKeepOriginal(e.target.checked)}
              className="h-5 w-5 shrink-0 accent-[var(--color-primary)]"
            />
            Conservar el sonido original del video (la canción suena debajo)
          </label>
          {others.length > 0 ? (
            <label className="flex min-h-touch items-center gap-3 text-base text-ink">
              <input
                type="checkbox"
                checked={allNetworks}
                onChange={(e) => setAllNetworks(e.target.checked)}
                className="h-5 w-5 shrink-0 accent-[var(--color-primary)]"
              />
              Usar la misma música en {others.map(networkName).join(', ')}
            </label>
          ) : null}
        </div>

        {applyError ? (
          <p role="alert" className="mt-4 rounded-md border border-sem-error-fg bg-sem-error-bg px-3 py-2 text-small font-semibold text-sem-error-fg">
            {applyError}
          </p>
        ) : null}

        <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:flex-wrap sm:justify-end">
          <Button variant="secondary" onClick={onClose} data-initial-focus disabled={busy}>
            Cancelar
          </Button>
          {item.musica ? (
            <Button
              variant="secondary"
              onClick={() => run(null)}
              disabled={busy && !removing}
              loading={busy && removing}
              loadingLabel="Quitando la música..."
            >
              Quitar música
            </Button>
          ) : null}
          <Button
            onClick={() => selected && run(selected)}
            disabled={!selected || (busy && removing)}
            loading={busy && !removing}
            loadingLabel="Poniendo la música..."
          >
            Poner esta música
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

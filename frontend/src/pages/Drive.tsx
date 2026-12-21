import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { FileImage, FolderOpen, RefreshCw } from 'lucide-react';
import { api, userMessage } from '../api/client';
import { useResource } from '../api/hooks';
import type { DriveFile, DriveFolder, DriveStatus, Page } from '../api/types';
import { Button } from '../components/ui/Button';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { StitchProgress } from '../components/ui/Skeleton';
import { useToast } from '../components/ui/Toast';
import { cn, formatDateTime } from '../lib/format';

/** Miniatura con respaldo: si la imagen no carga, se muestra un icono en lugar de la imagen rota. */
function DriveThumb({ src }: { src: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <FileImage size={36} aria-hidden="true" className="text-ink-muted" />;
  return <img src={src} alt="" loading="lazy" onError={() => setFailed(true)} className="h-full w-full object-cover" />;
}

export default function Drive() {
  const toast = useToast();
  const qc = useQueryClient();
  const [folder, setFolder] = useState<string | null>(null);
  const status = useResource<DriveStatus>('drive-status', '/api/drive/status', undefined, { refetchInterval: 5_000 });
  const folders = useResource<Page<DriveFolder>>('drive-folders', '/api/drive/folders');
  const files = useResource<Page<DriveFile>>('drive-files', '/api/drive/files', { carpeta: folder, page_size: 60 });

  const sync = useMutation({
    mutationFn: () => api.post('/api/drive/sync'),
    onSuccess: () => {
      toast.push({ tone: 'info', title: 'Sincronización iniciada', message: 'Revisaremos su carpeta de Drive. Sus archivos no se tocan.' });
      void qc.invalidateQueries({ queryKey: ['drive-status'] });
    },
    onError: (err) => toast.push({ tone: 'error', title: 'No se pudo sincronizar', message: userMessage(err) }),
  });

  const s = status.data;

  return (
    <>
      <PageHeader eyebrow="Contenido"
        title="Explorador de Drive"
        description="Las carpetas y archivos de PerchasContenido. Aquí solo se leen: el programa no cambia ni borra nada en su Drive."
        actions={
          <Button
            variant="primary"
            icon={<RefreshCw size={20} aria-hidden="true" />}
            loading={sync.isPending || s?.sincronizando}
            loadingLabel="Sincronizando..."
            onClick={() => sync.mutate()}
          >
            Sincronizar ahora
          </Button>
        }
      />

      <p className="mb-4 text-small text-ink-2">
        Última sincronización: {s?.ultima_sincronizacion ? formatDateTime(s.ultima_sincronizacion) : 'sin información'}
      </p>
      {s?.sincronizando ? (
        <div className="mb-4">
          <StitchProgress
            label={
              s.progreso
                ? `Revisando su carpeta de Drive... ${s.progreso.revisados} de ${s.progreso.total} archivos`
                : 'Revisando su carpeta de Drive...'
            }
          />
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
        <Card title="Carpetas">
          <ResourceView
            query={folders}
            endpoint="/api/drive/folders"
            notConnected={{
              title: 'Drive aún no está conectado',
              description: 'Falta conectar Google Drive con el programa. Cuando esté listo, verá aquí sus carpetas.',
              motif: 'rollo',
            }}
            empty={{ title: 'Sin carpetas todavía', description: 'Sincronice Drive para traer las carpetas de PerchasContenido.', motif: 'rollo' }}
            isEmpty={(d) => d.items.length === 0}
          >
            {(d) => (
              <ul className="space-y-0.5">
                <li>
                  <FolderButton label="Todas" active={folder === null} onClick={() => setFolder(null)} />
                </li>
                {d.items.map((f) => (
                  <li key={f.id}>
                    <FolderButton label={`${f.nombre} (${f.archivos})`} active={folder === f.id} onClick={() => setFolder(f.id)} />
                  </li>
                ))}
              </ul>
            )}
          </ResourceView>
        </Card>

        <Card title="Archivos">
          <ResourceView
            query={files}
            endpoint="/api/drive/files"
            fallback="cards"
            notConnected={{
              title: 'Los archivos aún no están conectados',
              description: 'Falta conectar la lista de archivos con el programa.',
              motif: 'rollo',
            }}
            empty={{ title: 'No hay archivos en esta carpeta', description: 'Elija otra carpeta o sincronice Drive.', motif: 'rollo' }}
            isEmpty={(d) => d.items.length === 0}
          >
            {(d) => (
              <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {d.items.map((f) => (
                  <li key={f.id} className="overflow-hidden rounded-lg border border-line bg-surface shadow-card">
                    <div className="flex aspect-video items-center justify-center bg-surface-3">
                      {f.miniatura_url ? (
                        <DriveThumb key={f.miniatura_url} src={f.miniatura_url} />
                      ) : (
                        <FolderOpen size={40} aria-hidden="true" className="text-ink-muted" />
                      )}
                    </div>
                    <div className="space-y-1 p-3">
                      <p className="break-words text-base font-semibold text-ink">{f.nombre}</p>
                      <p className="break-all font-mono text-[0.875rem] text-ink-muted">{f.ruta}</p>
                      <p className="text-small text-ink-2">
                        Último uso: {f.ultimo_uso ? formatDateTime(f.ultimo_uso) : 'todavía no se ha usado'}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </ResourceView>
        </Card>
      </div>
    </>
  );
}

function FolderButton({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        'flex min-h-touch w-full items-center gap-2 rounded-md px-3 text-left text-base',
        active ? 'bg-primary-soft font-semibold text-brand-fg' : 'hover:bg-surface-3',
      )}
    >
      <FolderOpen size={20} aria-hidden="true" className="shrink-0" />
      <span className="break-words">{label}</span>
    </button>
  );
}

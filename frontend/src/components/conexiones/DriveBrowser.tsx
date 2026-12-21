import { useState } from 'react';
import { ChevronRight, FileText, Folder } from 'lucide-react';
import { useResource } from '../../api/hooks';
import type { Page } from '../../api/types';
import type { DriveBrowseFolder } from '../../api/panel';
import { Button } from '../ui/Button';
import { ResourceView } from '../ui/PageParts';

export interface DriveBrowserProps {
  /** 'carpetas': /api/drive/folders?modo=seleccion; 'documentos': /api/master-document/candidates. */
  mode: 'carpetas' | 'documentos';
  /** Texto del botón para elegir la carpeta o el documento. */
  pickLabel: string;
  /** En modo carpetas también se puede elegir la carpeta en la que se está parado. */
  onPick: (item: { id: string; nombre: string; ruta: string }) => void;
  busy?: boolean;
}

interface Crumb {
  id: string;
  nombre: string;
}

/**
 * Explorador de Drive de solo lectura para elegir una carpeta o un documento.
 * Navega por niveles con migas de pan; nunca muestra ni pide IDs a mano.
 */
export function DriveBrowser({ mode, pickLabel, onPick, busy }: DriveBrowserProps) {
  const [trail, setTrail] = useState<Crumb[]>([{ id: 'root', nombre: 'Mi unidad' }]);
  const current = trail[trail.length - 1] as Crumb;
  const endpoint = mode === 'carpetas' ? '/api/drive/folders' : '/api/master-document/candidates';
  const query = mode === 'carpetas' ? { modo: 'seleccion', padre: current.id, page_size: 100 } : { padre: current.id, page_size: 100 };
  const q = useResource<Page<DriveBrowseFolder>>('drive-browse', endpoint, query);

  return (
    <div className="space-y-3">
      <nav aria-label="Ubicación en Drive">
        <ol className="flex flex-wrap items-center gap-1 text-small text-ink-2">
          {trail.map((c, i) => (
            <li key={`${c.id}-${i}`} className="flex items-center gap-1">
              {i > 0 ? <ChevronRight size={14} aria-hidden="true" /> : null}
              {i === trail.length - 1 ? (
                <span aria-current="location" className="font-semibold text-ink">
                  {c.nombre}
                </span>
              ) : (
                <button
                  type="button"
                  className="min-h-touch rounded-sm px-1 font-semibold text-brand-fg hover:underline"
                  onClick={() => setTrail((t) => t.slice(0, i + 1))}
                >
                  {c.nombre}
                </button>
              )}
            </li>
          ))}
        </ol>
      </nav>

      {mode === 'carpetas' && current.id !== 'root' ? (
        <Button
          variant="primary"
          disabled={busy}
          onClick={() => onPick({ id: current.id, nombre: current.nombre, ruta: trail.map((t) => t.nombre).join(' / ') })}
        >
          {pickLabel}: {current.nombre}
        </Button>
      ) : null}

      <ResourceView
        query={q}
        endpoint={endpoint}
        fallback="rows"
        notConnected={{ title: 'El explorador de Drive aún no está conectado', description: 'Falta conectar Drive con el programa.', motif: 'rollo' }}
        empty={{
          title: 'Esta carpeta está vacía',
          description: 'No hay subcarpetas aquí. Vuelva a una ubicación anterior con las migas de pan.',
          motif: 'rollo',
        }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
            {d.items.map((f) => {
              const isDoc = f.tipo === 'documento';
              return (
                <li key={f.id} className="flex flex-wrap items-center gap-3 p-3">
                  {isDoc ? (
                    <FileText size={20} aria-hidden="true" className="shrink-0 text-accent" />
                  ) : (
                    <Folder size={20} aria-hidden="true" className="shrink-0 text-brand-fg" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-base font-semibold text-ink">{f.nombre}</p>
                    {!isDoc ? <p className="text-small text-ink-2">{f.archivos} archivos</p> : null}
                  </div>
                  {isDoc ? (
                    <Button variant="primary" className="px-3 text-small" disabled={busy} onClick={() => onPick({ id: f.id, nombre: f.nombre, ruta: f.ruta })}>
                      {pickLabel}
                      <span className="sr-only">: {f.nombre}</span>
                    </Button>
                  ) : (
                    <Button variant="secondary" className="px-3 text-small" onClick={() => setTrail((t) => [...t, { id: f.id, nombre: f.nombre }])}>
                      Abrir{' '}<span className="sr-only">{f.nombre}</span>
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </ResourceView>
    </div>
  );
}

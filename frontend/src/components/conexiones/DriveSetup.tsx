import { useEffect, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { api } from '../../api/client';
import { useResource } from '../../api/hooks';
import { useAction } from '../../api/panel';
import type { CategoryMap, DriveRoot } from '../../api/panel';
import { AVISO_DRIVE } from '../../legal/avisos';
import { formatDateTime } from '../../lib/format';
import { Button, IconButton } from '../ui/Button';
import { FormField, TextInput } from '../ui/FormField';
import { Card, ResourceView } from '../ui/PageParts';
import { DriveBrowser } from './DriveBrowser';

/** Carpeta raíz de contenido y mapa "nombre de carpeta -> categoría". */
export function DriveRootCard() {
  const q = useResource<DriveRoot>('drive-root', '/api/drive/root');
  const [choosing, setChoosing] = useState(false);
  const save = useAction<string>({
    run: (folder_id) => api.put('/api/drive/root', { folder_id }),
    invalidate: ['drive-root', 'drive', 'system-status'],
    okTitle: 'Carpeta raíz elegida',
    okMessage: 'Perchas leerá el contenido de esa carpeta. La primera sincronización puede tardar unos minutos.',
    errorTitle: 'No se pudo elegir la carpeta',
    onDone: () => setChoosing(false),
  });
  return (
    <Card title="Carpeta raíz de contenido en Drive">
      <ResourceView
        query={q}
        endpoint="/api/drive/root"
        fallback="cards"
        notConnected={{ title: 'La carpeta raíz aún no está conectada', description: 'Falta conectar Drive con el programa.', motif: 'rollo' }}
        empty={{ title: 'Sin datos de la carpeta raíz', description: 'El programa todavía no informó la carpeta.' }}
      >
        {(r) => (
          <div className="space-y-4">
            {r.id ? (
              <p className="text-base text-ink">
                Carpeta actual: <strong>{r.nombre ?? 'sin nombre'}</strong>
                {r.elegida_en ? <span className="text-ink-2"> (elegida el {formatDateTime(r.elegida_en)})</span> : null}
              </p>
            ) : (
              <p className="text-base text-ink-2">Todavía no ha elegido la carpeta donde están sus fotos y videos.</p>
            )}
            <p className="text-small text-ink-2">{AVISO_DRIVE}</p>
            {choosing ? (
              <div className="space-y-3">
                <DriveBrowser
                  mode="carpetas"
                  pickLabel="Elegir esta carpeta"
                  busy={save.isPending}
                  onPick={(f) => save.mutate(f.id)}
                />
                <Button variant="secondary" onClick={() => setChoosing(false)}>
                  Cancelar
                </Button>
              </div>
            ) : (
              <Button variant={r.id ? 'secondary' : 'primary'} onClick={() => setChoosing(true)}>
                {r.id ? 'Cambiar carpeta raíz' : 'Elegir carpeta raíz'}
              </Button>
            )}
          </div>
        )}
      </ResourceView>
    </Card>
  );
}

interface Row {
  carpeta: string;
  categoria: string;
}
const SLUG = /^[a-z0-9_]+$/;

export function CategoryMapCard() {
  const q = useResource<CategoryMap>('drive-category-map', '/api/drive/category-map');
  return (
    <Card title="Mapa de categorías">
      <p className="mb-3 text-small text-ink-2">
        Diga a qué categoría pertenece cada carpeta de Drive. La categoría usa minúsculas, números y guion bajo (por ejemplo, <span className="font-mono">dotaciones</span>).
      </p>
      <ResourceView
        query={q}
        endpoint="/api/drive/category-map"
        fallback="cards"
        notConnected={{ title: 'El mapa de categorías aún no está conectado', description: 'Falta conectar Drive con el programa.', motif: 'carrete' }}
        empty={{ title: 'Sin mapa', description: 'No se pudo leer el mapa.' }}
      >
        {(m) => <CategoryMapForm initial={m.items} />}
      </ResourceView>
    </Card>
  );
}

function CategoryMapForm({ initial }: { initial: Record<string, string> }) {
  const toRows = (m: Record<string, string>): Row[] => Object.entries(m).map(([carpeta, categoria]) => ({ carpeta, categoria }));
  const [rows, setRows] = useState<Row[]>(toRows(initial));
  const [err, setErr] = useState<string>();
  useEffect(() => setRows(toRows(initial)), [initial]);
  const save = useAction<Record<string, string>>({
    run: (items) => api.put('/api/drive/category-map', { items }),
    invalidate: ['drive-category-map'],
    okTitle: 'Mapa guardado',
    errorTitle: 'No se pudo guardar el mapa',
  });
  const set = (i: number, patch: Partial<Row>) => setRows((cur) => cur.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const dirty = JSON.stringify(rows) !== JSON.stringify(toRows(initial));
  return (
    <form
      noValidate
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        const items: Record<string, string> = {};
        for (const r of rows) {
          const c = r.carpeta.trim();
          const k = r.categoria.trim();
          if (!c && !k) continue;
          if (!c) return setErr('Una fila no tiene nombre de carpeta. Escríbalo o bórrela.');
          if (!SLUG.test(k)) return setErr(`La categoría de «${c}» solo puede tener minúsculas sin tildes, números y guion bajo.`);
          if (c in items) return setErr(`La carpeta «${c}» aparece dos veces.`);
          items[c] = k;
        }
        setErr(undefined);
        save.mutate(items);
      }}
    >
      {rows.length === 0 ? <p className="text-base text-ink-2">Todavía no hay carpetas asignadas. Agregue una fila.</p> : null}
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-end gap-3">
          <FormField label={`Carpeta de Drive ${i + 1}`} className="min-w-[10rem] flex-1">
            {(p) => <TextInput {...p} value={r.carpeta} onChange={(e) => set(i, { carpeta: e.target.value })} />}
          </FormField>
          <FormField label={`Categoría ${i + 1}`} className="min-w-[10rem] flex-1">
            {(p) => <TextInput {...p} value={r.categoria} onChange={(e) => set(i, { categoria: e.target.value })} className="font-mono" />}
          </FormField>
          <IconButton label={`Quitar la fila ${i + 1}`} onClick={() => setRows((cur) => cur.filter((_, k) => k !== i))}>
            <Trash2 size={20} aria-hidden="true" />
          </IconButton>
        </div>
      ))}
      {err ? (
        <p role="alert" className="text-small font-semibold text-sem-error-fg">
          {err}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" icon={<Plus size={16} aria-hidden="true" />} onClick={() => setRows((cur) => [...cur, { carpeta: '', categoria: '' }])}>
          Agregar fila
        </Button>
        <Button type="submit" disabled={!dirty} loading={save.isPending} loadingLabel="Guardando...">
          Guardar mapa
        </Button>
      </div>
    </form>
  );
}

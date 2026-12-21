import { useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../api/client';
import { useResource } from '../api/hooks';
import { NETWORK_LABELS } from '../api/types';
import type { NetworkId, Page } from '../api/types';
import { useAction } from '../api/panel';
import type { Competitor } from '../api/panel';
import { Button } from '../components/ui/Button';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { FormField, SelectInput, TextInput } from '../components/ui/FormField';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';

const ENDPOINT = '/api/competitors';

interface Draft {
  nombre: string;
  enlace: string;
  nota: string;
  red: '' | NetworkId;
}
const EMPTY: Draft = { nombre: '', enlace: '', nota: '', red: '' };

function validLink(v: string): boolean {
  if (!v) return true;
  try {
    const u = new URL(v);
    return u.protocol === 'https:' || u.protocol === 'http:';
  } catch {
    return false;
  }
}

function CompetitorForm({ initial, editingId, onDone }: { initial: Draft; editingId: number | null; onDone: () => void }) {
  const [d, setD] = useState<Draft>(initial);
  const [errs, setErrs] = useState<Partial<Record<keyof Draft, string>>>({});
  const save = useAction<Draft>({
    run: (v) => {
      const body = { nombre: v.nombre.trim(), enlace: v.enlace.trim() || null, nota: v.nota.trim() || null, red: v.red || null, origen: 'manual' };
      return editingId === null ? api.post(ENDPOINT, body) : api.put(`${ENDPOINT}/${editingId}`, body);
    },
    invalidate: ['competitors'],
    okTitle: editingId === null ? 'Competidor agregado' : 'Competidor actualizado',
    errorTitle: 'No se pudo guardar el competidor',
    onDone,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const er: typeof errs = {};
    if (!d.nombre.trim()) er.nombre = 'Escriba el nombre del negocio competidor.';
    if (!validLink(d.enlace.trim())) er.enlace = 'Escriba el enlace completo, empezando por https://';
    setErrs(er);
    if (Object.keys(er).length === 0) save.mutate(d);
  };
  return (
    <form onSubmit={submit} noValidate className="space-y-4" aria-label={editingId === null ? 'Agregar competidor' : 'Editar competidor'}>
      <div className="grid gap-3 md:grid-cols-2">
        <FormField label="Nombre del negocio" error={errs.nombre}>
          {(p) => <TextInput {...p} maxLength={200} value={d.nombre} onChange={(e) => setD({ ...d, nombre: e.target.value })} />}
        </FormField>
        <FormField label="Red principal (opcional)">
          {(p) => (
            <SelectInput {...p} value={d.red} onChange={(e) => setD({ ...d, red: e.target.value as Draft['red'] })}>
              <option value="">Sin elegir</option>
              {(Object.keys(NETWORK_LABELS) as NetworkId[]).map((n) => (
                <option key={n} value={n}>
                  {NETWORK_LABELS[n]}
                </option>
              ))}
            </SelectInput>
          )}
        </FormField>
      </div>
      <FormField label="Enlace público (opcional)" hint="Perchas no abre este enlace: solo lo guarda para que usted lo consulte." error={errs.enlace}>
        {(p) => <TextInput {...p} type="url" inputMode="url" maxLength={500} value={d.enlace} onChange={(e) => setD({ ...d, enlace: e.target.value })} />}
      </FormField>
      <FormField label="Nota (opcional)" hint="Lo que usted observa. No escriba datos de clientes.">
        {(p) => (
          <textarea {...p} rows={3} maxLength={2000} className="field-control py-2" value={d.nota} onChange={(e) => setD({ ...d, nota: e.target.value })} />
        )}
      </FormField>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={save.isPending} loadingLabel="Guardando...">
          {editingId === null ? 'Agregar competidor' : 'Guardar cambios'}
        </Button>
        {editingId !== null ? (
          <Button variant="secondary" onClick={onDone}>
            Cancelar
          </Button>
        ) : null}
      </div>
    </form>
  );
}

/** Competidores: lista, alta, edición y borrado. Solo se guarda lo que el dueño escribe. */
export default function Competidores() {
  const q = useResource<Page<Competitor>>('competitors', ENDPOINT, { page_size: 100 });
  const [editing, setEditing] = useState<Competitor | null>(null);
  const [del, setDel] = useState<Competitor | null>(null);
  const remove = useAction<number>({
    run: (id) => api.delete(`${ENDPOINT}/${id}`),
    invalidate: ['competitors'],
    okTitle: 'Competidor eliminado',
    errorTitle: 'No se pudo eliminar',
    onDone: () => setDel(null),
  });

  return (
    <>
      <PageHeader eyebrow="Contenido"
        title="Competidores"
        description="Negocios que usted quiere tener a la vista. Perchas no visita sus páginas ni estima sus cifras: solo guarda lo que usted anota."
      />
      <div className="space-y-6">
        <Card title={editing ? `Editar: ${editing.nombre}` : 'Agregar un competidor'}>
          <CompetitorForm
            key={editing?.id ?? 'nuevo'}
            editingId={editing?.id ?? null}
            initial={
              editing
                ? { nombre: editing.nombre, enlace: editing.enlace ?? '', nota: editing.nota ?? '', red: editing.red ?? '' }
                : EMPTY
            }
            onDone={() => setEditing(null)}
          />
        </Card>

        <ResourceView
          query={q}
          endpoint={ENDPOINT}
          fallback="cards"
          notConnected={{ title: 'La competencia aún no está conectada', description: 'Falta conectar el registro de competencia con el programa.', motif: 'rollo' }}
          empty={{ title: 'Todavía no hay competidores', description: 'Agregue el primero con el formulario de arriba.', motif: 'rollo' }}
          isEmpty={(d) => d.items.length === 0}
        >
          {(d) => (
            <ul aria-label="Competidores registrados" className="card divide-y divide-line">
              {d.items.map((c) => (
                <li key={c.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="text-base font-semibold text-ink">
                      {c.nombre}
                      {c.red ? <span className="ml-2 text-small font-normal text-ink-2">{NETWORK_LABELS[c.red]}</span> : null}
                    </p>
                    {c.enlace ? <p className="break-all font-mono text-[0.875rem] text-ink-2">{c.enlace}</p> : null}
                    <p className="text-small text-ink-2">{c.nota ?? 'Sin nota. Lo que no sea público no se estima.'}</p>
                  </div>
                  <div className="flex gap-2">
                    <Button variant="secondary" className="px-3 text-small" onClick={() => setEditing(c)}>
                      Editar{' '}<span className="sr-only">{c.nombre}</span>
                    </Button>
                    <Button variant="danger" className="px-3 text-small" onClick={() => setDel(c)}>
                      Eliminar{' '}<span className="sr-only">{c.nombre}</span>
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </ResourceView>
      </div>

      <ConfirmDialog
        open={del !== null}
        title="¿Eliminar este competidor?"
        description={del ? `Se borrará «${del.nombre}» de su lista.` : ''}
        keeps="No afecta publicaciones ni estadísticas."
        confirmLabel="Eliminar"
        busy={remove.isPending}
        onConfirm={() => del && remove.mutate(del.id)}
        onCancel={() => setDel(null)}
      />
    </>
  );
}

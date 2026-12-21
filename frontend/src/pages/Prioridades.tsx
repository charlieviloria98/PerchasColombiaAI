import { useEffect, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api, userMessage } from '../api/client';
import { useResource } from '../api/hooks';
import type { Page, Priority } from '../api/types';
import { Button } from '../components/ui/Button';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { useToast } from '../components/ui/Toast';
import { ReglasAdminCard } from './ReglasAdmin';
import { ReglasCard } from './ReglasCard';

const ENDPOINT = '/api/priorities';

function clamp(n: number): number {
  return Math.min(100, Math.max(0, Math.round(n)));
}

function Editor({ initial }: { initial: Priority[] }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [rows, setRows] = useState<Priority[]>(initial);
  useEffect(() => setRows(initial), [initial]);
  const dirty = JSON.stringify(rows) !== JSON.stringify(initial);

  const save = useMutation({
    mutationFn: () => api.put(ENDPOINT, { items: rows }),
    onSuccess: () => {
      toast.push({ tone: 'exito', title: 'Listo', message: 'Las prioridades quedaron guardadas.' });
      void qc.invalidateQueries({ queryKey: ['priorities'] });
    },
    onError: (err) => toast.push({ tone: 'error', title: 'No se pudieron guardar las prioridades', message: userMessage(err) }),
  });

  const set = (i: number, peso: number) =>
    setRows((cur) => cur.map((r, idx) => (idx === i ? { ...r, peso: clamp(peso) } : r)));

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
        {rows.map((r, i) => (
          <li key={r.categoria} className="flex flex-wrap items-center gap-4 p-4">
            <label htmlFor={`p-${i}-range`} className="min-w-[10rem] flex-1 text-base font-semibold text-ink">
              {r.categoria}
            </label>
            <input
              id={`p-${i}-range`}
              type="range"
              min={0}
              max={100}
              value={r.peso}
              onChange={(e) => set(i, Number(e.target.value))}
              className="h-11 min-w-[10rem] flex-[2] accent-[var(--color-primary)]"
            />
            <input
              aria-label={`Valor de ${r.categoria}`}
              type="number"
              min={0}
              max={100}
              inputMode="numeric"
              value={r.peso}
              onChange={(e) => set(i, Number(e.target.value))}
              className="field-control num w-24 text-right"
            />
          </li>
        ))}
      </ul>
      <div className="mt-4 flex items-center justify-end gap-3">
        {dirty ? <span className="text-small font-semibold text-sem-aviso-fg">Cambios sin guardar</span> : null}
        <Button type="submit" disabled={!dirty} loading={save.isPending} loadingLabel="Guardando...">
          Guardar cambios
        </Button>
      </div>
    </form>
  );
}

export default function Prioridades() {
  const q = useResource<Page<Priority>>('priorities', ENDPOINT);
  return (
    <>
      <PageHeader eyebrow="Contenido"
        title="Prioridades y reglas"
        description="Cuánto peso tiene cada categoría al elegir qué publicar. La IA solo ajusta dentro de los límites que se definan aquí."
      />
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        notConnected={{
          title: 'Las prioridades aún no están conectadas',
          description: 'Falta conectar las prioridades con el programa. Cuando esté listo, podrá ajustar el peso de cada categoría.',
          motif: 'carrete',
        }}
        empty={{
          title: 'Todavía no hay categorías',
          description: 'Las categorías salen del documento maestro. Cárguelo en Configuración, Documento maestro.',
          motif: 'carrete',
        }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => <Editor initial={d.items} />}
      </ResourceView>
      <ReglasAdminCard />
      <ReglasCard />
    </>
  );
}

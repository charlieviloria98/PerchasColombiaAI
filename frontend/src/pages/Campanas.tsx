import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { api, userMessage } from '../api/client';
import { useResource } from '../api/hooks';
import { NETWORKS, NETWORK_LABELS } from '../api/types';
import type { Campaign, NetworkId, Page } from '../api/types';
import { Button } from '../components/ui/Button';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { FormField, TextInput } from '../components/ui/FormField';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { useToast } from '../components/ui/Toast';

const ENDPOINT = '/api/campaigns';
const STATE_LABEL: Record<Campaign['estado'], string> = { borrador: 'Borrador', activa: 'Activa', finalizada: 'Finalizada' };

const COLUMNS: Column<Campaign>[] = [
  { key: 'nombre', header: 'Campaña', cell: (c) => <span className="font-semibold">{c.nombre}</span> },
  { key: 'fechas', header: 'Fechas', cell: (c) => `${c.inicia} al ${c.termina}` },
  { key: 'redes', header: 'Redes', cell: (c) => c.redes.map((r) => NETWORK_LABELS[r]).join(', ') },
  { key: 'estado', header: 'Estado', cell: (c) => STATE_LABEL[c.estado] },
];

interface Errs {
  nombre?: string;
  fechas?: string;
  redes?: string;
}

function NewCampaignForm({ onDone }: { onDone: () => void }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [nombre, setNombre] = useState('');
  const [inicia, setInicia] = useState('');
  const [termina, setTermina] = useState('');
  const [redes, setRedes] = useState<NetworkId[]>([]);
  const [errors, setErrors] = useState<Errs>({});

  const create = useMutation({
    mutationFn: () => api.post(ENDPOINT, { nombre: nombre.trim(), inicia, termina, redes }),
    onSuccess: () => {
      toast.push({ tone: 'exito', title: 'Listo', message: 'La campaña quedó guardada como borrador.' });
      void qc.invalidateQueries({ queryKey: ['campaigns'] });
      onDone();
    },
    onError: (err) => toast.push({ tone: 'error', title: 'No se pudo guardar la campaña', message: userMessage(err) }),
  });

  const validate = (): Errs => {
    const e: Errs = {};
    if (!nombre.trim()) e.nombre = 'Escriba un nombre para la campaña.';
    if (!inicia || !termina) e.fechas = 'Elija la fecha de inicio y la de fin.';
    else if (termina < inicia) e.fechas = 'La fecha de fin no puede ser anterior a la de inicio.';
    if (redes.length === 0) e.redes = 'Elija al menos una red.';
    return e;
  };

  return (
    <Card title="Nueva campaña" className="mb-6">
      <form
        noValidate
        className="grid gap-4 md:grid-cols-2"
        onSubmit={(ev) => {
          ev.preventDefault();
          const e = validate();
          setErrors(e);
          if (Object.keys(e).length === 0) create.mutate();
        }}
      >
        <FormField label="Nombre de la campaña" error={errors.nombre} className="md:col-span-2">
          {(p) => (
            <TextInput
              {...p}
              value={nombre}
              onChange={(e) => setNombre(e.target.value)}
              onBlur={() => setErrors((x) => ({ ...x, nombre: validate().nombre }))}
            />
          )}
        </FormField>
        <FormField label="Inicia" error={errors.fechas}>
          {(p) => <TextInput {...p} type="date" value={inicia} onChange={(e) => setInicia(e.target.value)} />}
        </FormField>
        <FormField label="Termina">
          {(p) => <TextInput {...p} type="date" value={termina} onChange={(e) => setTermina(e.target.value)} />}
        </FormField>
        <fieldset className="md:col-span-2">
          <legend className="mb-1 text-small font-semibold text-ink">Redes</legend>
          <div className="flex flex-wrap gap-2">
            {NETWORKS.map((n) => (
              <label key={n} className="inline-flex min-h-touch cursor-pointer items-center gap-2 rounded-md border-[1.5px] border-line-strong px-3 text-base">
                <input
                  type="checkbox"
                  className="h-5 w-5 accent-[var(--color-primary)]"
                  checked={redes.includes(n)}
                  onChange={() => setRedes((cur) => (cur.includes(n) ? cur.filter((x) => x !== n) : [...cur, n]))}
                />
                {NETWORK_LABELS[n]}
              </label>
            ))}
          </div>
          {errors.redes ? <p className="mt-1 text-small font-semibold text-sem-error-fg">{errors.redes}</p> : null}
        </fieldset>
        <div className="flex justify-end gap-2 md:col-span-2">
          <Button variant="secondary" onClick={onDone}>
            Cancelar
          </Button>
          <Button type="submit" loading={create.isPending} loadingLabel="Guardando...">
            Guardar campaña
          </Button>
        </div>
      </form>
    </Card>
  );
}

export default function Campanas() {
  const q = useResource<Page<Campaign>>('campaigns', ENDPOINT);
  const [creating, setCreating] = useState(false);

  return (
    <>
      <PageHeader
        title="Campañas"
        description="Promociones con fechas, redes y condiciones propias."
        actions={
          <Button icon={<Plus size={20} aria-hidden="true" />} onClick={() => setCreating(true)} disabled={creating}>
            Nueva campaña
          </Button>
        }
      />
      {creating ? <NewCampaignForm onDone={() => setCreating(false)} /> : null}
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        notConnected={{
          title: 'Las campañas aún no están conectadas',
          description: 'Falta conectar las campañas con el programa. Cuando esté listo, verá aquí la lista y podrá crearlas.',
          motif: 'carrete',
        }}
        empty={{ title: 'Todavía no hay campañas', description: 'Cree la primera con el botón "Nueva campaña".', motif: 'carrete' }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <DataTable
            caption="Campañas"
            columns={COLUMNS}
            rows={d.items}
            getRowKey={(c) => c.id}
            summary={`Mostrando ${d.items.length} de ${d.total} campañas`}
            renderCard={(c) => (
              <div className="space-y-1">
                <p className="text-base font-semibold text-ink">{c.nombre}</p>
                <p className="text-small text-ink-2">
                  {c.inicia} al {c.termina} · {STATE_LABEL[c.estado]}
                </p>
                <p className="text-small text-ink-2">{c.redes.map((r) => NETWORK_LABELS[r]).join(', ')}</p>
              </div>
            )}
          />
        )}
      </ResourceView>
    </>
  );
}

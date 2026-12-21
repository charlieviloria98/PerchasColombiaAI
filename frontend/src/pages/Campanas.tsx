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
import { PromotionsPanel } from '../components/campanas/PromotionsPanel';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { CAMPAIGN_TRANSITIONS, campaignsApi } from '../api/campaignsApi';
import type { CampaignState } from '../api/campaignsApi';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { useToast } from '../components/ui/Toast';

const ENDPOINT = '/api/campaigns';
const STATE_LABEL: Record<Campaign['estado'], string> = { borrador: 'Borrador', activa: 'Activa', finalizada: 'Finalizada' };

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
              <label key={n} className="inline-flex min-h-touch cursor-pointer items-center gap-2 rounded-full border border-line-strong bg-surface px-4 text-base transition-colors duration-fast hover:bg-surface-2 has-[:checked]:border-primary has-[:checked]:bg-primary-soft has-[:checked]:font-semibold has-[:checked]:text-brand-fg">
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
  const qc = useQueryClient();
  const toast = useToast();
  const [creating, setCreating] = useState(false);
  const [promos, setPromos] = useState<Campaign | null>(null);
  const [finishing, setFinishing] = useState<Campaign | null>(null);
  const [busy, setBusy] = useState(false);

  const setState = async (c: Campaign, estado: CampaignState) => {
    setBusy(true);
    try {
      await campaignsApi.setState(c.id, estado);
      toast.push({ tone: 'exito', title: 'Listo', message: `La campaña «${c.nombre}» quedó ${STATE_LABEL[estado].toLowerCase()}.` });
      void qc.invalidateQueries({ queryKey: ['campaigns'] });
      setFinishing(null);
    } catch (e) {
      toast.push({ tone: 'error', title: 'No se pudo cambiar el estado', message: userMessage(e) });
    } finally {
      setBusy(false);
    }
  };

  const today = new Date().toISOString().slice(0, 10);
  const actions = (c: Campaign) => (
    <div className="flex flex-wrap gap-2">
      {CAMPAIGN_TRANSITIONS[c.estado].map((t) => (
        <Button
          key={t.to}
          variant={t.danger ? 'danger' : 'secondary'}
          className="px-3 text-small"
          disabled={busy}
          onClick={() => (t.to === 'finalizada' ? setFinishing(c) : void setState(c, t.to))}
        >
          {t.label}
          <span className="sr-only"> la campaña {c.nombre}</span>
        </Button>
      ))}
      <Button variant="secondary" className="px-3 text-small" onClick={() => setPromos(c)}>
        Promociones<span className="sr-only"> de {c.nombre}</span>
      </Button>
    </div>
  );
  const dateNote = (c: Campaign) =>
    c.estado === 'activa' && c.termina < today ? (
      <span className="block text-small font-semibold text-sem-aviso-fg">Su fecha de fin ya pasó: finalícela.</span>
    ) : null;

  const columns: Column<Campaign>[] = [
    { key: 'nombre', header: 'Campaña', cell: (c) => <span className="font-semibold">{c.nombre}</span> },
    { key: 'fechas', header: 'Fechas', cell: (c) => <>{c.inicia} al {c.termina}{dateNote(c)}</> },
    { key: 'redes', header: 'Redes', cell: (c) => c.redes.map((r) => NETWORK_LABELS[r]).join(', ') },
    { key: 'estado', header: 'Estado', cell: (c) => STATE_LABEL[c.estado] },
    { key: 'acciones', header: 'Acciones', cell: actions },
  ];

  return (
    <>
      <PageHeader eyebrow="Contenido"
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
            columns={columns}
            rows={d.items}
            getRowKey={(c) => String(c.id)}
            summary={`Mostrando ${d.items.length} de ${d.total} campañas`}
            renderCard={(c) => (
              <div className="space-y-1">
                <p className="text-base font-semibold text-ink">{c.nombre}</p>
                <p className="text-small text-ink-2">
                  {c.inicia} al {c.termina} · {STATE_LABEL[c.estado]}
                </p>
                {dateNote(c)}
                <p className="text-small text-ink-2">{c.redes.map((r) => NETWORK_LABELS[r]).join(', ')}</p>
                {actions(c)}
              </div>
            )}
          />
        )}
      </ResourceView>
      {promos ? <PromotionsPanel key={promos.id} campaignId={promos.id} campaignName={promos.nombre} onClose={() => setPromos(null)} /> : null}
      <ConfirmDialog
        open={finishing !== null}
        tone="danger"
        title="¿Finalizar esta campaña?"
        description="Una campaña finalizada deja de usarse en la programación. Sus publicaciones ya hechas se conservan."
        confirmLabel="Finalizar campaña"
        busy={busy}
        onConfirm={() => finishing && void setState(finishing, 'finalizada')}
        onCancel={() => setFinishing(null)}
      />
    </>
  );
}

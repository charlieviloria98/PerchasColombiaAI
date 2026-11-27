import { useState } from 'react';
import type { FormEvent } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { userMessage } from '../../api/client';
import { useResource } from '../../api/hooks';
import { campaignsApi, isExpired } from '../../api/campaignsApi';
import type { Promotion, PromotionInput } from '../../api/campaignsApi';
import { formatDateTime } from '../../lib/format';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { FormField, TextInput } from '../ui/FormField';
import { Card, ResourceView } from '../ui/PageParts';
import { useToast } from '../ui/Toast';

/** `2026-12-01T08:00` (campo datetime-local) a ISO con la zona de Bogotá. */
const toBogota = (local: string): string => (local.length === 16 ? `${local}:00-05:00` : `${local}-05:00`);
/** ISO con zona a valor de datetime-local en hora de Bogotá. */
const fromIso = (iso: string): string => {
  const d = new Date(new Date(iso).getTime() - 5 * 3600_000);
  return Number.isNaN(d.getTime()) ? '' : d.toISOString().slice(0, 16);
};

export function promotionState(p: Promotion, now = Date.now()): string {
  if (isExpired(p, now)) return 'Vencida';
  if (!p.activa) return 'Inactiva';
  return p.vigente_ahora ? 'Vigente' : 'Aún no empieza';
}

interface FormErrs {
  titulo?: string;
  condiciones?: string;
  fechas?: string;
}

function PromotionForm({ initial, busy, onSubmit, onCancel }: { initial?: Promotion; busy: boolean; onSubmit: (b: PromotionInput) => void; onCancel: () => void }) {
  const [titulo, setTitulo] = useState(initial?.titulo ?? '');
  const [cond, setCond] = useState(initial?.condiciones_autorizadas ?? '');
  const [desde, setDesde] = useState(initial ? fromIso(initial.vigente_desde) : '');
  const [hasta, setHasta] = useState(initial ? fromIso(initial.vigente_hasta) : '');
  const [activa, setActiva] = useState(initial?.activa ?? true);
  const [errs, setErrs] = useState<FormErrs>({});
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const x: FormErrs = {};
    if (!titulo.trim()) x.titulo = 'Escriba el nombre de la promoción.';
    if (!cond.trim()) x.condiciones = 'Escriba las condiciones tal como usted las autoriza (precio, fechas, restricciones).';
    if (!desde || !hasta) x.fechas = 'Elija desde cuándo y hasta cuándo está vigente.';
    else if (hasta <= desde) x.fechas = 'La fecha de fin debe ser posterior a la de inicio.';
    setErrs(x);
    if (Object.keys(x).length) return;
    onSubmit({ titulo: titulo.trim(), condiciones_autorizadas: cond.trim(), vigente_desde: toBogota(desde), vigente_hasta: toBogota(hasta), activa });
  };
  return (
    <form noValidate onSubmit={submit} className="grid gap-3 rounded-lg border border-line p-3 md:grid-cols-2" aria-label={initial ? 'Editar promoción' : 'Nueva promoción'}>
      <FormField label="Nombre de la promoción" error={errs.titulo} className="md:col-span-2">
        {(p) => <TextInput {...p} maxLength={200} value={titulo} onChange={(e) => setTitulo(e.target.value)} />}
      </FormField>
      <FormField
        label="Condiciones autorizadas"
        error={errs.condiciones}
        hint="Solo lo que usted autoriza decir. La IA no inventa descuentos ni precios."
        className="md:col-span-2"
      >
        {(p) => <TextInput {...p} maxLength={2000} value={cond} onChange={(e) => setCond(e.target.value)} />}
      </FormField>
      <FormField label="Vigente desde (hora de Colombia)" error={errs.fechas}>
        {(p) => <TextInput {...p} type="datetime-local" value={desde} onChange={(e) => setDesde(e.target.value)} />}
      </FormField>
      <FormField label="Vigente hasta (hora de Colombia)">
        {(p) => <TextInput {...p} type="datetime-local" value={hasta} onChange={(e) => setHasta(e.target.value)} />}
      </FormField>
      <label className="flex items-center gap-3 text-base text-ink md:col-span-2">
        <input type="checkbox" className="h-5 w-5 accent-[var(--color-primary)]" checked={activa} onChange={(e) => setActiva(e.target.checked)} />
        Promoción activa
      </label>
      <div className="flex flex-wrap justify-end gap-2 md:col-span-2">
        <Button variant="secondary" onClick={onCancel} disabled={busy}>
          Cancelar
        </Button>
        <Button type="submit" loading={busy} loadingLabel="Guardando...">
          Guardar promoción
        </Button>
      </div>
    </form>
  );
}

/** Promociones de una campaña: lista, crear, editar y borrar. Avisa de las vencidas. */
export function PromotionsPanel({ campaignId, campaignName, onClose }: { campaignId: string | number; campaignName: string; onClose: () => void }) {
  const path = campaignsApi.promotions(campaignId);
  const q = useResource<Promotion[]>('campaign-promotions', path);
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState<Promotion | 'new' | null>(null);
  const [removing, setRemoving] = useState<Promotion | null>(null);
  const [busy, setBusy] = useState(false);

  const done = (title: string) => {
    toast.push({ tone: 'exito', title });
    void qc.invalidateQueries({ queryKey: ['campaign-promotions'] });
    void qc.invalidateQueries({ queryKey: ['campaigns'] });
  };
  const run = async (fn: () => Promise<unknown>, title: string, errTitle: string) => {
    setBusy(true);
    try {
      await fn();
      done(title);
      setEditing(null);
      setRemoving(null);
    } catch (e) {
      toast.push({ tone: 'error', title: errTitle, message: userMessage(e) });
    } finally {
      setBusy(false);
    }
  };

  const expired = (q.data ?? []).filter((p) => isExpired(p));

  return (
    <Card title={`Promociones de «${campaignName}»`} className="mt-6">
      <div className="space-y-4">
        {expired.length > 0 ? (
          <p role="alert" className="rounded-md bg-sem-aviso-bg p-3 text-small font-semibold text-sem-aviso-fg">
            {expired.length === 1 ? 'Hay 1 promoción vencida' : `Hay ${expired.length} promociones vencidas`}: no se publica. Renueve sus fechas o bórrela.
          </p>
        ) : null}
        <ResourceView
          query={q}
          endpoint={path}
          fallback="cards"
          notConnected={{ title: 'Las promociones aún no están conectadas', description: 'Falta conectar las promociones con el programa.' }}
          empty={{ title: 'Esta campaña no tiene promociones', description: 'Agregue la primera con el botón «Nueva promoción».' }}
          isEmpty={(d) => d.length === 0}
        >
          {(d) => (
            <ul className="space-y-2" aria-label="Promociones">
              {d.map((p) => (
                <li key={p.id} className="rounded-lg border border-line p-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 space-y-1">
                      <p className="text-base font-semibold text-ink">
                        {p.titulo} <span className="text-small font-semibold text-ink-2">· {promotionState(p)}</span>
                      </p>
                      <p className="text-small text-ink-2">
                        {formatDateTime(p.vigente_desde)} a {formatDateTime(p.vigente_hasta)}
                      </p>
                      <p className="text-small text-ink">{p.condiciones_autorizadas}</p>
                    </div>
                    <div className="flex gap-2">
                      <Button variant="secondary" className="px-3 text-small" onClick={() => setEditing(p)}>
                        Editar<span className="sr-only"> {p.titulo}</span>
                      </Button>
                      <Button variant="danger" className="px-3 text-small" onClick={() => setRemoving(p)}>
                        Borrar<span className="sr-only"> {p.titulo}</span>
                      </Button>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </ResourceView>

        {editing ? (
          <PromotionForm
            key={editing === 'new' ? 'new' : editing.id}
            initial={editing === 'new' ? undefined : editing}
            busy={busy}
            onCancel={() => setEditing(null)}
            onSubmit={(b) =>
              void run(
                () => (editing === 'new' ? campaignsApi.createPromotion(campaignId, b) : campaignsApi.updatePromotion(campaignId, editing.id, b)),
                'Promoción guardada',
                'No se pudo guardar la promoción',
              )
            }
          />
        ) : null}

        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setEditing('new')} disabled={editing !== null}>
            Nueva promoción
          </Button>
          <Button variant="secondary" onClick={onClose}>
            Cerrar promociones
          </Button>
        </div>
      </div>
      <ConfirmDialog
        open={removing !== null}
        tone="danger"
        title="¿Borrar esta promoción?"
        description={removing ? `Se borra «${removing.titulo}» de la campaña. No se puede deshacer.` : ''}
        confirmLabel="Borrar promoción"
        busy={busy}
        onConfirm={() => removing && void run(() => campaignsApi.deletePromotion(campaignId, removing.id), 'Promoción borrada', 'No se pudo borrar la promoción')}
        onCancel={() => setRemoving(null)}
      />
    </Card>
  );
}

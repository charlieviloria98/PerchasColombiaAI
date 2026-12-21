import { useEffect, useState } from 'react';
import { CircleX, Info, OctagonAlert, TriangleAlert } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { api } from '../api/client';
import { useResource } from '../api/hooks';
import type { Page } from '../api/types';
import { useAction } from '../api/panel';
import type { AppNotification } from '../api/panel';
import { Button } from '../components/ui/Button';
import { Switch } from '../components/ui/FormField';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { cn, formatDateTime } from '../lib/format';

const LEVEL: Record<AppNotification['nivel'], { label: string; Icon: LucideIcon; cls: string }> = {
  info: { label: 'Información', Icon: Info, cls: 'text-sem-info-fg' },
  advertencia: { label: 'Advertencia', Icon: TriangleAlert, cls: 'text-sem-aviso-fg' },
  error: { label: 'Error', Icon: CircleX, cls: 'text-sem-error-fg' },
  critica: { label: 'Crítica', Icon: OctagonAlert, cls: 'text-sem-error-fg' },
};

interface Prefs {
  errores: boolean;
  presupuesto: boolean;
  resumen_semanal: boolean;
}
const PREF_ROWS: { key: keyof Prefs; label: string }[] = [
  { key: 'errores', label: 'Avisarme cuando una publicación falle' },
  { key: 'presupuesto', label: 'Avisarme al llegar al 80 % del presupuesto o del tope de IA' },
  { key: 'resumen_semanal', label: 'Avisarme cuando esté listo el informe semanal' },
];

export function NotificationPrefsForm({ initial }: { initial: Prefs }) {
  const [v, setV] = useState(initial);
  useEffect(() => setV(initial), [initial]);
  const save = useAction<Prefs>({
    run: (b) => api.put('/api/settings/notifications', b),
    invalidate: ['settings-notifications'],
    okTitle: 'Listo',
    okMessage: 'Los ajustes de avisos quedaron guardados.',
    errorTitle: 'No se pudo guardar',
  });
  const dirty = JSON.stringify(v) !== JSON.stringify(initial);
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(v);
      }}
    >
      {PREF_ROWS.map((r) => (
        <div key={r.key} className="flex flex-wrap items-center justify-between gap-3">
          <p className="min-w-[12rem] flex-1 text-base text-ink">{r.label}</p>
          <Switch label={r.label} checked={v[r.key]} onChange={(val) => setV((cur) => ({ ...cur, [r.key]: val }))} />
        </div>
      ))}
      <div className="flex items-center justify-end gap-3">
        {dirty ? <span className="text-small font-semibold text-sem-aviso-fg">Cambios sin guardar</span> : null}
        <Button type="submit" disabled={!dirty} loading={save.isPending} loadingLabel="Guardando...">
          Guardar ajustes
        </Button>
      </div>
    </form>
  );
}

/** Notificaciones: lista, marcar como leídas y ajustes de avisos. */
export default function Notificaciones() {
  const [soloNuevas, setSoloNuevas] = useState(false);
  const list = useResource<Page<AppNotification>>('notifications', '/api/notifications', { solo_no_leidas: soloNuevas, page_size: 50 });
  const prefs = useResource<Prefs>('settings-notifications', '/api/settings/notifications');
  const readOne = useAction<number>({
    run: (id) => api.post(`/api/notifications/${id}/read`),
    invalidate: ['notifications'],
    errorTitle: 'No se pudo marcar como leída',
  });
  const readAll = useAction<void, { marcadas: number }>({
    run: () => api.post('/api/notifications/read-all'),
    invalidate: ['notifications'],
    okTitle: 'Listo',
    okMessage: (r) => (r.marcadas === 0 ? 'No había avisos nuevos.' : `Se marcaron ${r.marcadas} avisos como leídos.`),
    errorTitle: 'No se pudieron marcar',
  });

  return (
    <>
      <PageHeader eyebrow="Sistema"
        title="Notificaciones"
        description="Avisos del programa: fallos, presupuesto e informes. Los críticos quedan aquí hasta que usted los lea."
        actions={
          <Button variant="secondary" onClick={() => readAll.mutate()} loading={readAll.isPending} loadingLabel="Marcando...">
            Marcar todas como leídas
          </Button>
        }
      />
      <div className="space-y-6">
        <section aria-label="Lista de avisos" className="space-y-3">
          <label className="flex min-h-touch items-center gap-2 text-base text-ink">
            <input type="checkbox" className="h-5 w-5 accent-[var(--color-primary)]" checked={soloNuevas} onChange={(e) => setSoloNuevas(e.target.checked)} />
            Mostrar solo los no leídos
          </label>
          <ResourceView
            query={list}
            endpoint="/api/notifications"
            fallback="rows"
            notConnected={{ title: 'Las notificaciones aún no están conectadas', description: 'Falta conectar los avisos con el programa.', motif: 'carrete' }}
            empty={{
              title: soloNuevas ? 'No tiene avisos sin leer' : 'Todavía no hay avisos',
              description: 'Cuando algo necesite su atención, aparecerá aquí y en la campana de arriba.',
              motif: 'carrete',
            }}
            isEmpty={(d) => d.items.length === 0}
          >
            {(d) => (
              <ul className="space-y-2">
                {d.items.map((n) => {
                  const { Icon, label, cls } = LEVEL[n.nivel];
                  return (
                    <li key={n.id} className={cn('card flex flex-wrap items-start gap-3', !n.leida && 'border-[color-mix(in_srgb,var(--color-accent)_35%,transparent)] bg-[color-mix(in_srgb,var(--color-accent-soft)_35%,var(--color-surface))]')}>
                      <Icon size={20} aria-hidden="true" className={cn('mt-0.5 shrink-0', cls)} />
                      <div className="min-w-0 flex-1">
                        <p className="text-base font-semibold text-ink">
                          <span className="sr-only">{label}: </span>
                          {n.titulo}
                          {!n.leida ? <span className="ml-2 rounded-full bg-accent-soft px-2 py-0.5 text-chip font-semibold text-accent">Nueva</span> : null}
                        </p>
                        <p className="text-base text-ink-2">{n.mensaje}</p>
                        <p className="text-small text-ink-muted">{formatDateTime(n.creada_en)}</p>
                      </div>
                      {!n.leida ? (
                        <Button variant="secondary" className="px-3 text-small" onClick={() => readOne.mutate(n.id)} disabled={readOne.isPending}>
                          Marcar como leída<span className="sr-only">: {n.titulo}</span>
                        </Button>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            )}
          </ResourceView>
        </section>

        <Card title="Ajustes de avisos">
          <ResourceView
            query={prefs}
            endpoint="/api/settings/notifications"
            fallback="cards"
            notConnected={{ title: 'Los ajustes aún no están conectados', description: 'Falta conectar este ajuste con el programa.' }}
            empty={{ title: 'Sin preferencias', description: 'Todavía no hay preferencias de avisos.' }}
          >
            {(p) => <NotificationPrefsForm initial={p} />}
          </ResourceView>
        </Card>
      </div>
    </>
  );
}

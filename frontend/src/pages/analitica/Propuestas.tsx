import { useState } from 'react';
import { ArrowRight } from 'lucide-react';
import { api } from '../../api/client';
import { useResource } from '../../api/hooks';
import type { Page } from '../../api/types';
import { useAction } from '../../api/panel';
import type { Proposal } from '../../api/panel';
import { Button } from '../../components/ui/Button';
import { ConfirmDialog } from '../../components/ui/ConfirmDialog';
import { ResourceView } from '../../components/ui/PageParts';
import { formatCOP, formatDateTime } from '../../lib/format';

const ESTADO = { propuesta: 'Esperando su decisión', aceptada: 'Aceptada', rechazada: 'Rechazada', invalida: 'Ya no es válida' } as const;
const ESTADO_CLS = {
  propuesta: 'bg-sem-info-bg text-sem-info-fg',
  aceptada: 'bg-sem-exito-bg text-sem-exito-fg',
  rechazada: 'bg-surface-3 text-ink-2',
  invalida: 'bg-sem-aviso-bg text-sem-aviso-fg',
} as const;

const show = (p: Proposal, v: number | null | undefined): string => {
  if (v === null || v === undefined) return 'Sin valor';
  return p.tipo === 'presupuesto' ? formatCOP(v) : `${v}`;
};

function supportRows(soporte: Record<string, unknown>): [string, string][] {
  return Object.entries(soporte)
    .filter(([, v]) => typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean')
    .map(([k, v]) => [k.replace(/_/g, ' '), String(v)]);
}

/** Propuestas de pesos y presupuesto: se aplican solo si usted las acepta. */
export function Propuestas() {
  const q = useResource<Page<Proposal>>('analytics-proposals', '/api/analytics/proposals');
  const [target, setTarget] = useState<{ p: Proposal; kind: 'accept' | 'reject' } | null>(null);
  const decide = useAction<{ id: number; kind: 'accept' | 'reject' }>({
    run: ({ id, kind }) => api.post(`/api/analytics/proposals/${id}/${kind}`),
    invalidate: ['analytics-proposals', 'priorities', 'settings-budget'],
    okTitle: 'Decisión registrada',
    okMessage: 'Quedó anotada en el registro de auditoría.',
    errorTitle: 'No se pudo registrar la decisión',
    onDone: () => setTarget(null),
  });

  return (
    <div className="space-y-4">
      <p className="max-w-prose text-base text-ink-2">
        La IA propone ajustes dentro de los límites que usted definió. Nada cambia hasta que acepte, y los cambios de presupuesto son solo un registro: Perchas no compra anuncios.
      </p>
      <ResourceView
        query={q}
        endpoint="/api/analytics/proposals"
        fallback="cards"
        notConnected={{ title: 'Las propuestas aún no están conectadas', description: 'Falta conectar la analítica con el programa.', motif: 'carrete' }}
        empty={{ title: 'No hay propuestas', description: 'Aparecen cuando las recomendaciones sugieren cambiar un peso o el presupuesto.', motif: 'carrete' }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul className="space-y-4">
            {d.items.map((p) => (
              <li key={p.id} className="card space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <h3 className="text-h3 font-semibold text-ink">
                    {p.tipo === 'peso' ? 'Peso de la categoría' : 'Presupuesto'}: {p.objetivo}
                  </h3>
                  <span className={`inline-flex h-7 items-center rounded-full px-2.5 text-chip font-semibold ${ESTADO_CLS[p.estado]}`}>{ESTADO[p.estado]}</span>
                </div>
                <p className="text-base text-ink">{p.descripcion}</p>
                <p className="num flex flex-wrap items-center gap-2 text-h3 font-semibold text-ink">
                  <span>{show(p, p.actual)}</span>
                  <ArrowRight size={18} aria-hidden="true" />
                  <span className="sr-only">cambia a</span>
                  <span className="text-accent">{show(p, p.propuesto)}</span>
                </p>
                {p.rango && p.rango.length === 2 ? (
                  <p className="text-small text-ink-2">
                    Rango permitido: {show(p, p.rango[0])} a {show(p, p.rango[1])}
                  </p>
                ) : null}
                <p className="text-small text-ink-2">
                  <strong className="text-ink">Por qué:</strong> {p.motivo} (confianza {p.confianza})
                </p>
                {supportRows(p.soporte).length > 0 ? (
                  <details className="text-small text-ink-2">
                    <summary className="cursor-pointer font-semibold text-brand-fg">Ver datos de soporte</summary>
                    <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
                      {supportRows(p.soporte).map(([k, v]) => (
                        <div key={k} className="contents">
                          <dt className="font-semibold capitalize text-ink">{k}</dt>
                          <dd>{v}</dd>
                        </div>
                      ))}
                    </dl>
                  </details>
                ) : null}
                <p className="text-small text-ink-muted">
                  Creada el {formatDateTime(p.creada_en)}
                  {p.decidida_en ? `. Decidida el ${formatDateTime(p.decidida_en)}` : ''}
                </p>
                {p.estado === 'propuesta' ? (
                  <div className="flex flex-wrap gap-2">
                    <Button onClick={() => setTarget({ p, kind: 'accept' })}>
                      Aceptar{' '}<span className="sr-only">la propuesta de {p.objetivo}</span>
                    </Button>
                    <Button variant="secondary" onClick={() => setTarget({ p, kind: 'reject' })}>
                      Rechazar{' '}<span className="sr-only">la propuesta de {p.objetivo}</span>
                    </Button>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </ResourceView>

      <ConfirmDialog
        open={target !== null}
        tone={target?.kind === 'accept' ? 'primary' : 'danger'}
        title={target?.kind === 'accept' ? '¿Aceptar esta propuesta?' : '¿Rechazar esta propuesta?'}
        description={
          target
            ? target.kind === 'accept'
              ? `Se cambiará «${target.p.objetivo}» de ${show(target.p, target.p.actual)} a ${show(target.p, target.p.propuesto)}.`
              : 'No se cambiará nada. La propuesta queda marcada como rechazada.'
            : ''
        }
        keeps={target?.kind === 'accept' ? 'Podrá volver a cambiar el valor a mano cuando quiera.' : undefined}
        confirmLabel={target?.kind === 'accept' ? 'Aceptar propuesta' : 'Rechazar propuesta'}
        busy={decide.isPending}
        onConfirm={() => target && decide.mutate({ id: target.p.id, kind: target.kind })}
        onCancel={() => setTarget(null)}
      />
    </div>
  );
}

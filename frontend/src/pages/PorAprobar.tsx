import { APPROVALS_ENDPOINT, useApprovals } from '../api/approvals';
import type { ApprovalItem } from '../api/types';
import { ApprovalCard } from '../components/approvals/ApprovalCard';
import { NetworkBadge } from '../components/ui/NetworkBadge';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { NETWORK_LABELS, NETWORKS } from '../api/types';
import { formatDateTime } from '../lib/format';

/** Agrupa por publicación (post): una tarjeta por archivo y hora, con una pestaña por red. */
function groupByPost(items: ApprovalItem[]): ApprovalItem[][] {
  const groups = new Map<number, ApprovalItem[]>();
  for (const item of items) {
    const list = groups.get(item.post_id);
    if (list) list.push(item);
    else groups.set(item.post_id, [item]);
  }
  return [...groups.values()];
}

/**
 * Por aprobar (ADR-021): nada se publica sin la aprobación del dueño. Si una publicación llega a su hora
 * sin aprobar, el sistema la omite y avisa; nunca se publica por defecto.
 */
export default function PorAprobar() {
  const q = useApprovals();
  return (
    <>
      <PageHeader
        eyebrow="Hoy"
        title="Por aprobar"
        description="Nada se publica sin su aprobación. Revise cada publicación y apruébela antes de su hora; si no la aprueba a tiempo, no se publica."
      />
      <ResourceView
        query={q}
        endpoint={APPROVALS_ENDPOINT}
        fallback="cards"
        notConnected={{
          title: 'La aprobación de publicaciones aún no está conectada',
          description: 'Cuando el programa la tenga lista, aquí verá cada publicación para aprobarla, editarla o rechazarla.',
          motif: 'aguja',
        }}
        empty={{
          title: 'No hay nada por aprobar',
          description: 'Cuando el sistema prepare una publicación, aparecerá aquí para que la revise antes de su hora.',
          motif: 'bastidor',
        }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <div className="space-y-6">
            <ApprovalSummary items={d.items} total={d.total} />
            {groupByPost(d.items).map((group) => (
              <ApprovalCard key={group[0]?.post_id} items={group} />
            ))}
          </div>
        )}
      </ResourceView>
    </>
  );
}

/** Resumen sobre las tarjetas: cuántas esperan, en qué redes y cuál vence primero. */
function ApprovalSummary({ items, total }: { items: ApprovalItem[]; total: number }) {
  const counts = NETWORKS.map((n) => [n, items.filter((i) => i.red === n).length] as const).filter(([, c]) => c > 0);
  const next = items
    .map((i) => i.programada_para)
    .filter((x): x is string => Boolean(x))
    .sort()[0];
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-lg border border-line bg-surface px-4 py-3 sm:px-5">
      <p className="flex items-center gap-3 text-base font-semibold text-ink" aria-live="polite">
        <span aria-hidden="true" className="num inline-flex h-8 min-w-8 items-center justify-center rounded-full bg-status-aprobar-bg px-2 text-small font-bold text-status-aprobar-fg">
          {total}
        </span>
        <span>{total === 1 ? 'Hay 1 publicación esperando su aprobación.' : `Hay ${total} publicaciones esperando su aprobación.`}</span>
      </p>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-small text-ink-2">
        {counts.length > 0 ? (
          <ul aria-label="Por red" className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {counts.map(([n, c]) => (
              <li key={n} className="flex items-center gap-1.5">
                <NetworkBadge red={n} size={16} />
                {NETWORK_LABELS[n]} <span className="num font-semibold text-ink">{c}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {next ? (
          <p>
            La primera sale <span className="num font-semibold text-ink">{formatDateTime(next)}</span>
          </p>
        ) : null}
      </div>
    </div>
  );
}

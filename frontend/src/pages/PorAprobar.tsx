import { APPROVALS_ENDPOINT, useApprovals } from '../api/approvals';
import type { ApprovalItem } from '../api/types';
import { ApprovalCard } from '../components/approvals/ApprovalCard';
import { PageHeader, ResourceView } from '../components/ui/PageParts';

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
            <p className="text-small text-ink-2" aria-live="polite">
              {d.total === 1 ? 'Hay 1 publicación esperando su aprobación.' : `Hay ${d.total} publicaciones esperando su aprobación.`}
            </p>
            {groupByPost(d.items).map((group) => (
              <ApprovalCard key={group[0]?.post_id} items={group} />
            ))}
          </div>
        )}
      </ResourceView>
    </>
  );
}

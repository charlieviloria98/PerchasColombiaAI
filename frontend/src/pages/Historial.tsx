import { useState } from 'react';
import { useResource } from '../api/hooks';
import { NETWORKS, NETWORK_LABELS, PUBLICATION_STATUSES } from '../api/types';
import type { Page, Post } from '../api/types';
import { PostCard, postTitle } from '../components/PostParts';
import { DataTable } from '../components/ui/DataTable';
import type { Column, SortState } from '../components/ui/DataTable';
import { FormField, SelectInput, TextInput } from '../components/ui/FormField';
import { FilterBar, PageHeader, ResourceView } from '../components/ui/PageParts';
import { NetworkBadge } from '../components/ui/NetworkBadge';
import { SimulatorBadge } from '../components/ui/SimulatorBadge';
import { StatusChip, statusText } from '../components/ui/StatusChip';
import { formatDateTime } from '../lib/format';

const ENDPOINT = '/api/posts';
const PAGE_SIZE = 25;

const COLUMNS: Column<Post>[] = [
  {
    key: 'titulo',
    header: 'Publicación',
    sortable: true,
    cell: (p) => (
      <div>
        <p className="font-semibold">{postTitle(p)}</p>
        <p className="font-mono text-[0.875rem] text-ink-muted">{p.id}</p>
      </div>
    ),
  },
  {
    key: 'red',
    header: 'Red',
    sortable: true,
    cell: (p) => (
      <span className="inline-flex items-center gap-2 whitespace-nowrap">
        <NetworkBadge red={p.red} />
        {NETWORK_LABELS[p.red]}
      </span>
    ),
  },
  {
    key: 'estado',
    header: 'Estado',
    sortable: true,
    cell: (p) => (
      <div className="flex flex-wrap items-center gap-1.5">
        <StatusChip status={p.estado} externalId={p.external_id} />
        {p.simulado ? <SimulatorBadge /> : null}
      </div>
    ),
  },
  {
    key: 'fecha',
    header: 'Fecha',
    sortable: true,
    className: 'whitespace-nowrap',
    cell: (p) => <span className="num text-small text-ink-2">{formatDateTime(p.publicada_en ?? p.programada_para)}</span>,
  },
  { key: 'resultado', header: 'Resultado', cell: (p) => <span className="text-small text-ink-2">{p.motivo ?? '—'}</span> },
];

export default function Historial() {
  const [q, setQ] = useState('');
  const [red, setRed] = useState('');
  const [estado, setEstado] = useState('');
  const [sort, setSort] = useState<SortState | null>({ key: 'fecha', dir: 'desc' });
  const [page, setPage] = useState(1);

  const query = useResource<Page<Post>>('posts', ENDPOINT, {
    q,
    red,
    estado,
    orden: sort ? `${sort.key}:${sort.dir}` : undefined,
    page,
    page_size: PAGE_SIZE,
  });
  const filtered = Boolean(q || red || estado);

  return (
    <>
      <PageHeader eyebrow="Contenido" title="Historial" description="Todo lo que se publicó, se programó o falló, con el motivo y el texto usado." />
      <FilterBar
        label="Filtros del historial"
        onClear={() => {
          setQ('');
          setRed('');
          setEstado('');
          setPage(1);
        }}
      >
        <FormField label="Buscar" className="w-full sm:w-64">
          {(p) => (
            <TextInput {...p} type="search" value={q} placeholder="Título o texto" onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          )}
        </FormField>
        <FormField label="Red" className="w-full sm:w-48">
          {(p) => (
            <SelectInput {...p} value={red} onChange={(e) => { setRed(e.target.value); setPage(1); }}>
              <option value="">Todas</option>
              {NETWORKS.map((n) => (
                <option key={n} value={n}>
                  {NETWORK_LABELS[n]}
                </option>
              ))}
            </SelectInput>
          )}
        </FormField>
        <FormField label="Estado" className="w-full sm:w-48">
          {(p) => (
            <SelectInput {...p} value={estado} onChange={(e) => { setEstado(e.target.value); setPage(1); }}>
              <option value="">Todos</option>
              {PUBLICATION_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {statusText(s)}
                </option>
              ))}
            </SelectInput>
          )}
        </FormField>
      </FilterBar>

      <ResourceView
        query={query}
        endpoint={ENDPOINT}
        notConnected={{
          title: 'El historial aún no está conectado',
          description: 'Falta conectar el historial con el programa. Cuando esté listo, aquí verá cada publicación con su estado y el motivo de cada resultado.',
          motif: 'rollo',
        }}
        empty={{
          title: filtered ? 'Ninguna publicación coincide con los filtros' : 'Todavía no hay publicaciones en el historial',
          description: filtered
            ? 'Pruebe con otros filtros o pulse "Limpiar filtros".'
            : 'Cuando se programe o se publique algo, quedará registrado aquí.',
          motif: 'rollo',
        }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <DataTable
            caption="Historial de publicaciones"
            columns={COLUMNS}
            rows={d.items}
            getRowKey={(p) => p.id}
            renderCard={(p) => <PostCard post={p} />}
            sort={sort}
            onSortChange={setSort}
            summary={`Mostrando ${d.items.length} de ${d.total} publicaciones`}
            page={page}
            pageSize={PAGE_SIZE}
            total={d.total}
            onPageChange={setPage}
          />
        )}
      </ResourceView>
    </>
  );
}

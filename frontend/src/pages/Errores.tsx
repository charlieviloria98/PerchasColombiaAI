import { useMutation, useQueryClient } from '@tanstack/react-query';
import { CircleAlert, TriangleAlert } from 'lucide-react';
import { api, userMessage } from '../api/client';
import { useResource } from '../api/hooks';
import type { ErrorLogEntry, Page } from '../api/types';
import { Button } from '../components/ui/Button';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { useToast } from '../components/ui/Toast';
import { formatDateTime } from '../lib/format';

const ENDPOINT = '/api/errors';

function Severity({ value }: { value: ErrorLogEntry['gravedad'] }) {
  const high = value === 'alta';
  const Icon = high ? CircleAlert : TriangleAlert;
  const text = value === 'alta' ? 'Alta' : value === 'media' ? 'Media' : 'Baja';
  return (
    <span
      className={`inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-chip font-semibold ${
        high ? 'bg-sem-error-bg text-sem-error-fg' : 'bg-sem-aviso-bg text-sem-aviso-fg'
      }`}
    >
      <Icon size={16} aria-hidden="true" />
      Gravedad {text.toLowerCase()}
    </span>
  );
}

export default function Errores() {
  const toast = useToast();
  const qc = useQueryClient();
  const q = useResource<Page<ErrorLogEntry>>('errors', ENDPOINT);

  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'retry' | 'reviewed' }) => api.post(`${ENDPOINT}/${encodeURIComponent(id)}/${action}`),
    onSuccess: (_d, v) => {
      toast.push({
        tone: 'exito',
        title: v.action === 'retry' ? 'Reintento en marcha' : 'Marcado como revisado',
      });
      void qc.invalidateQueries({ queryKey: ['errors'] });
    },
    onError: (err) => toast.push({ tone: 'error', title: 'No se pudo completar la acción', message: userMessage(err) }),
  });

  const actions = (e: ErrorLogEntry) => (
    <div className="flex flex-wrap gap-2">
      {e.reintentable ? (
        <Button variant="secondary" className="min-h-touch px-3 text-small" onClick={() => act.mutate({ id: e.id, action: 'retry' })}>
          Reintentar
        </Button>
      ) : null}
      {!e.revisado ? (
        <Button variant="tertiary" className="px-3 text-small" onClick={() => act.mutate({ id: e.id, action: 'reviewed' })}>
          Marcar como revisado
        </Button>
      ) : (
        <span className="text-small text-ink-2">Revisado</span>
      )}
    </div>
  );

  const columns: Column<ErrorLogEntry>[] = [
    { key: 'gravedad', header: 'Gravedad', cell: (e) => <Severity value={e.gravedad} /> },
    { key: 'cuando', header: 'Cuándo', className: 'whitespace-nowrap', cell: (e) => <span className="num text-small text-ink-2">{formatDateTime(e.ocurrio_en)}</span> },
    { key: 'que_paso', header: 'Qué pasó', cell: (e) => <span className="font-medium">{e.que_paso}</span> },
    { key: 'que_hacer', header: 'Qué hacer', cell: (e) => <span className="text-ink-2">{e.que_hacer}</span> },
    { key: 'acciones', header: 'Acciones', cell: actions },
  ];

  return (
    <>
      <PageHeader eyebrow="Rendimiento" title="Registro de errores" description="Qué falló, qué hacer y cómo reintentarlo. Nada de esto toca sus archivos originales." />
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        notConnected={{
          title: 'El registro de errores aún no está conectado',
          description: 'Falta conectar el registro con el programa. Cuando esté listo, verá aquí cada problema con lo que debe hacer.',
          motif: 'historial',
        }}
        empty={{ title: 'Todo en *orden*', description: 'No hay errores para revisar. Si algo falla, aparecerá aquí con lo que debe hacer.', motif: 'historial' }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <DataTable
            caption="Registro de errores"
            columns={columns}
            rows={d.items}
            getRowKey={(e) => e.id}
            summary={`Mostrando ${d.items.length} de ${d.total} errores`}
            renderCard={(e) => (
              <div className="space-y-2">
                <Severity value={e.gravedad} />
                <p className="text-base font-semibold text-ink">{e.que_paso}</p>
                <p className="text-small text-ink-2">{e.que_hacer}</p>
                <p className="text-small text-ink-muted">{formatDateTime(e.ocurrio_en)}</p>
                {actions(e)}
              </div>
            )}
          />
        )}
      </ResourceView>
    </>
  );
}

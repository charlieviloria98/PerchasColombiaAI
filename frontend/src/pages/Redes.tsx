import { CircleCheck, Unplug } from 'lucide-react';
import { useResource } from '../api/hooks';
import { NETWORK_LABELS } from '../api/types';
import type { NetworkConnection, Page } from '../api/types';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { SimulatorBadge } from '../components/ui/SimulatorBadge';
import { formatDateTime } from '../lib/format';

const ENDPOINT = '/api/networks';

export default function Redes() {
  const q = useResource<Page<NetworkConnection>>('networks', ENDPOINT);
  return (
    <>
      <PageHeader
        title="Redes sociales"
        description="Una tarjeta por red: si está conectada, con qué permisos y si publica de verdad o en modo SIMULADOR."
      />
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        fallback="cards"
        notConnected={{
          title: 'Las redes aún no están conectadas',
          description: 'Falta conectar el estado de las redes con el programa. Cuando esté listo, verá aquí cada red y su modo (Real o SIMULADOR).',
          motif: 'aguja',
        }}
        empty={{ title: 'Todavía no hay redes configuradas', description: 'Conecte una red para empezar a publicar.', motif: 'aguja' }}
        isEmpty={(d) => d.items.length === 0}
      >
        {(d) => (
          <ul className="grid gap-4 md:grid-cols-2">
            {d.items.map((n) => (
              <li key={n.red} className="card space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-h3 font-semibold text-ink">{NETWORK_LABELS[n.red]}</h2>
                  {n.simulado ? <SimulatorBadge /> : <span className="text-chip font-semibold text-ink-2">Modo real</span>}
                </div>
                <p
                  className={`inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-chip font-semibold ${
                    n.conectada ? 'bg-sem-exito-bg text-sem-exito-fg' : 'bg-sem-error-bg text-sem-error-fg'
                  }`}
                >
                  {n.conectada ? <CircleCheck size={16} aria-hidden="true" /> : <Unplug size={16} aria-hidden="true" />}
                  {n.conectada ? 'Conectada' : 'Sin conexión'}
                </p>
                <p className="text-small text-ink-2">
                  Última publicación: {n.ultima_publicacion ? formatDateTime(n.ultima_publicacion) : 'todavía ninguna'}
                </p>
                {n.permisos && n.permisos.length > 0 ? (
                  <p className="text-small text-ink-2">Permisos: {n.permisos.join(', ')}</p>
                ) : null}
                {n.detalle ? <p className="text-small text-ink-2">{n.detalle}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </ResourceView>
    </>
  );
}

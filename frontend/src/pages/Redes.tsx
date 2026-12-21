import { CircleCheck, TriangleAlert, Unplug } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useSystemStatus } from '../api/hooks';
import { NETWORK_LABELS, NETWORKS } from '../api/types';
import type { HealthState, NetworkId, ServiceStatus } from '../api/types';
import { Button } from '../components/ui/Button';
import { PageHeader, ResourceView } from '../components/ui/PageParts';
import { SimulatorBadge } from '../components/ui/SimulatorBadge';
import { formatDateTime } from '../lib/format';

const ENDPOINT = '/api/system/status';

const STATE: Record<HealthState, { text: string; cls: string; Icon: typeof CircleCheck }> = {
  funcionando: { text: 'Conectada y funcionando', cls: 'bg-sem-exito-bg text-sem-exito-fg', Icon: CircleCheck },
  avisos: { text: 'Conectada, con avisos', cls: 'bg-sem-aviso-bg text-sem-aviso-fg', Icon: TriangleAlert },
  sin_conexion: { text: 'Sin conexión', cls: 'bg-sem-error-bg text-sem-error-fg', Icon: Unplug },
  sin_configurar: { text: 'Sin configurar', cls: 'bg-surface-3 text-ink-2', Icon: Unplug },
  verificando: { text: 'Verificando...', cls: 'bg-surface-3 text-ink-2', Icon: Unplug },
};

const ASSISTED: Partial<Record<NetworkId, string>> = {
  tiktok: 'Asistida: Perchas deja el paquete listo y usted publica desde el celular.',
  whatsapp: 'Asistida: Perchas deja el paquete listo y usted publica desde el celular.',
};

/** Estado de cada red a partir de /api/system/status (Instagram y Facebook salen de Composio). */
export default function Redes() {
  const q = useSystemStatus();
  return (
    <>
      <PageHeader eyebrow="Sistema"
        title="Redes sociales"
        description="Una tarjeta por red: si está conectada y si publica de verdad o en modo SIMULADOR."
        actions={
          <Link
            to="/conexiones"
            className="inline-flex min-h-touch items-center rounded-md border border-line bg-surface px-5 text-base font-semibold text-ink shadow-soft transition-colors duration-fast hover:border-line-strong hover:bg-surface-2"
          >
            Conectar o cambiar cuentas
          </Link>
        }
      />
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        fallback="cards"
        notConnected={{
          title: 'Las redes aún no informan su estado',
          description: 'Falta conectar el estado de las redes con el programa. Cuando esté listo, verá aquí cada red y su modo (Real o SIMULADOR).',
          motif: 'aguja',
        }}
        empty={{
          title: 'Todavía no hay redes configuradas',
          description: 'Conecte Composio en Conexiones para empezar a publicar.',
          motif: 'aguja',
          action: (
            <Link to="/conexiones">
              <Button>Ir a Conexiones</Button>
            </Link>
          ),
        }}
        isEmpty={(d) => d.servicios.filter((s) => (NETWORKS as readonly string[]).includes(s.id)).length === 0}
      >
        {(d) => (
          <ul className="grid gap-4 md:grid-cols-2">
            {NETWORKS.map((n) => {
              const s: ServiceStatus | undefined = d.servicios.find((x) => x.id === n);
              if (!s) return null;
              const st = STATE[s.estado];
              return (
                <li key={n} className="card space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-h3 font-semibold text-ink">{NETWORK_LABELS[n]}</h2>
                    {s.simulado ? <SimulatorBadge /> : <span className="text-chip font-semibold text-ink-2">Modo real</span>}
                  </div>
                  <p className={`inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-chip font-semibold ${st.cls}`}>
                    <st.Icon size={16} aria-hidden="true" />
                    {st.text}
                  </p>
                  {ASSISTED[n] ? <p className="text-small text-ink-2">{ASSISTED[n]}</p> : null}
                  {s.detalle ? <p className="text-small text-ink-2">{s.detalle}</p> : null}
                  {s.ultima_sincronizacion ? <p className="text-small text-ink-2">Última revisión: {formatDateTime(s.ultima_sincronizacion)}</p> : null}
                </li>
              );
            })}
          </ul>
        )}
      </ResourceView>
    </>
  );
}

import { useState } from 'react';
import { useResource } from '../api/hooks';
import { NETWORK_LABELS } from '../api/types';
import type { StatsResponse } from '../api/types';
import { NetworkLines } from '../components/charts/LazyCharts';
import { Button } from '../components/ui/Button';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { KpiCard, KpiStrip } from '../components/ui/KpiCard';
import { NETWORK_COLOR, NetworkBadge } from '../components/ui/NetworkBadge';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { formatNumber } from '../lib/format';

const ENDPOINT = '/api/stats';
type Row = StatsResponse['por_red'][number];

/** Barra de participación: color de la red y el porcentaje escrito (nunca solo la barra). */
function Share({ row, max }: { row: Row; max: number }) {
  const pct = max > 0 ? Math.round((row.alcance / max) * 100) : 0;
  return (
    <span className="flex items-center gap-3">
      <span aria-hidden="true" className="h-2 w-28 overflow-hidden rounded-full bg-surface-3">
        <span className="block h-full rounded-full" style={{ width: `${Math.max(pct, 2)}%`, background: NETWORK_COLOR[row.red] }} />
      </span>
      <span className="num w-10 text-right text-small text-ink-2">{pct} %</span>
    </span>
  );
}

const columnsFor = (max: number): Column<Row>[] => [
  {
    key: 'red',
    header: 'Red',
    cell: (r) => (
      <span className="inline-flex items-center gap-2 font-semibold">
        <NetworkBadge red={r.red} />
        {NETWORK_LABELS[r.red]}
      </span>
    ),
  },
  { key: 'participacion', header: 'Alcance relativo', cell: (r) => <Share row={r} max={max} /> },
  { key: 'alcance', header: 'Alcance', align: 'right', cell: (r) => formatNumber(r.alcance) },
  { key: 'interacciones', header: 'Interacciones', align: 'right', cell: (r) => formatNumber(r.interacciones) },
  { key: 'clics', header: 'Clics', align: 'right', cell: (r) => formatNumber(r.clics) },
];

export default function Estadisticas() {
  const q = useResource<StatsResponse>('stats', ENDPOINT);
  const [asTable, setAsTable] = useState(false);

  return (
    <>
      <PageHeader eyebrow="Rendimiento"
        title="Estadísticas"
        description="Alcance, interacciones y clics por red. Las cifras muestran lo que pasó; no afirman qué lo causó."
      />
      <ResourceView
        query={q}
        endpoint={ENDPOINT}
        fallback="cards"
        notConnected={{
          title: 'Las estadísticas aún no están conectadas',
          description: 'Falta conectar las estadísticas con el programa. Cuando esté listo, verá el alcance y las interacciones de cada red.',
          motif: 'bastidor',
        }}
        empty={{
          title: 'Todavía no hay estadísticas',
          description: 'Las cifras aparecen cuando las redes devuelven datos de publicaciones ya hechas. No las estimamos.',
          motif: 'bastidor',
        }}
        isEmpty={(d) => d.por_red.length === 0 && d.serie.length === 0}
      >
        {(d) => (
          <div className="space-y-6">
            <KpiStrip label="Totales del periodo" cols={3}>
              <KpiCard label="Alcance" value={formatNumber(d.por_red.reduce((a, r) => a + r.alcance, 0))} context="Personas que vieron algo" />
              <KpiCard label="Interacciones" value={formatNumber(d.por_red.reduce((a, r) => a + r.interacciones, 0))} context="Me gusta, comentarios y más" />
              <KpiCard label="Clics" value={formatNumber(d.por_red.reduce((a, r) => a + r.clics, 0))} context="Visitas desde las publicaciones" />
            </KpiStrip>
            <Card title="Comparación por red" description="El alcance relativo compara cada red con la de mayor alcance.">
              <DataTable
                caption="Comparación por red"
                columns={columnsFor(Math.max(0, ...d.por_red.map((r) => r.alcance)))}
                rows={d.por_red}
                getRowKey={(r) => r.red}
                renderCard={(r) => (
                  <div className="space-y-1">
                    <p className="flex items-center gap-2 text-base font-semibold">
                      <NetworkBadge red={r.red} />
                      {NETWORK_LABELS[r.red]}
                    </p>
                    <p className="text-small text-ink-2">
                      Alcance {formatNumber(r.alcance)} · Interacciones {formatNumber(r.interacciones)} · Clics {formatNumber(r.clics)}
                    </p>
                  </div>
                )}
              />
            </Card>
            <Card
              title="Alcance por día"
              description="Cada red con su color y una forma de marcador distinta."
              actions={
                <Button variant="secondary" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
                  {asTable ? 'Ver gráfica' : 'Ver como tabla'}
                </Button>
              }
            >
              {asTable ? (
                <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Tabla de alcance (se desplaza hacia los lados)">
                  <table className="w-full text-left text-table">
                    <caption className="sr-only">Alcance por día y por red</caption>
                    <thead>
                      <tr className="bg-surface-2">
                        <th scope="col" className="px-3 py-2 text-small font-semibold text-ink-2">Día</th>
                        {(['instagram', 'facebook', 'tiktok', 'whatsapp'] as const).map((n) => (
                          <th key={n} scope="col" className="px-3 py-2 text-right text-small font-semibold text-ink-2">
                            {NETWORK_LABELS[n]}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {d.serie.map((s) => (
                        <tr key={s.dia} className="border-t border-line">
                          <th scope="row" className="num px-3 py-2 font-mono text-small font-normal">{s.dia}</th>
                          {(['instagram', 'facebook', 'tiktok', 'whatsapp'] as const).map((n) => (
                            <td key={n} className="num px-3 py-2 text-right">
                              {s[n] === undefined ? 'No disponible' : formatNumber(s[n] as number)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <NetworkLines data={d.serie} />
              )}
            </Card>
          </div>
        )}
      </ResourceView>
    </>
  );
}

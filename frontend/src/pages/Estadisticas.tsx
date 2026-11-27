import { useState } from 'react';
import { useResource } from '../api/hooks';
import { NETWORK_LABELS } from '../api/types';
import type { StatsResponse } from '../api/types';
import { NetworkLines } from '../components/charts/LazyCharts';
import { Button } from '../components/ui/Button';
import { DataTable } from '../components/ui/DataTable';
import type { Column } from '../components/ui/DataTable';
import { Card, PageHeader, ResourceView } from '../components/ui/PageParts';
import { formatNumber } from '../lib/format';

const ENDPOINT = '/api/stats';
type Row = StatsResponse['por_red'][number];

const COLUMNS: Column<Row>[] = [
  { key: 'red', header: 'Red', cell: (r) => <span className="font-semibold">{NETWORK_LABELS[r.red]}</span> },
  { key: 'alcance', header: 'Alcance', align: 'right', cell: (r) => formatNumber(r.alcance) },
  { key: 'interacciones', header: 'Interacciones', align: 'right', cell: (r) => formatNumber(r.interacciones) },
  { key: 'clics', header: 'Clics', align: 'right', cell: (r) => formatNumber(r.clics) },
];

export default function Estadisticas() {
  const q = useResource<StatsResponse>('stats', ENDPOINT);
  const [asTable, setAsTable] = useState(false);

  return (
    <>
      <PageHeader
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
            <Card title="Comparación por red">
              <DataTable
                caption="Comparación por red"
                columns={COLUMNS}
                rows={d.por_red}
                getRowKey={(r) => r.red}
                renderCard={(r) => (
                  <div className="space-y-1">
                    <p className="text-base font-semibold">{NETWORK_LABELS[r.red]}</p>
                    <p className="text-small text-ink-2">
                      Alcance {formatNumber(r.alcance)} · Interacciones {formatNumber(r.interacciones)} · Clics {formatNumber(r.clics)}
                    </p>
                  </div>
                )}
              />
            </Card>
            <Card title="Alcance por día">
              <div className="mb-3 flex justify-end">
                <Button variant="secondary" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
                  {asTable ? 'Ver gráfica' : 'Ver como tabla'}
                </Button>
              </div>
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
                          <th scope="row" className="px-3 py-2 font-normal">{s.dia}</th>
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
